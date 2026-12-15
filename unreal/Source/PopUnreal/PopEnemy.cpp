#include "PopEnemy.h"

#include "Animation/AnimSingleNodeInstance.h"
#include "Animation/BlendSpace.h"
#include "Components/CapsuleComponent.h"
#include "Engine/DamageEvents.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "Kismet/GameplayStatics.h"
#include "PopAnim.h"
#include "PopCharacter.h"
#include "PopRewind.h"

namespace
{
	// SandMan_01 clips (tools/ue_characters.py): attacks 050/120, hit 023, death 007
	constexpr int32 ClipAttackA = 50, ClipAttackB = 120, ClipHurt = 23, ClipDown = 7;
}

APopEnemy::APopEnemy()
{
	PrimaryActorTick.bCanEverTick = true;
	GetCapsuleComponent()->InitCapsuleSize(38.f, 92.f);
	bUseControllerRotationYaw = false;
	GetCharacterMovement()->bOrientRotationToMovement = true;
	GetCharacterMovement()->RotationRate = FRotator(0.f, 360.f, 0.f);
	GetCharacterMovement()->MaxWalkSpeed = 190.f;
	AutoPossessAI = EAutoPossessAI::PlacedInWorldOrSpawned;
	Rewind = CreateDefaultSubobject<UPopRewindComponent>(TEXT("Rewind"));
}

void APopEnemy::BeginPlay()
{
	Super::BeginPlay();
	Health = MaxHealth;
	const FString Base = FString::Printf(TEXT("/Game/Pop/Characters/%s/"), *CharacterName);
	if (USkeletalMesh* SK = LoadObject<USkeletalMesh>(nullptr, *(Base + TEXT("SK_") + CharacterName + TEXT(".SK_") + CharacterName)))
	{
		GetMesh()->SetSkeletalMeshAsset(SK);
		GetMesh()->SetRelativeLocationAndRotation(FVector(0.f, 0.f, -GetCapsuleComponent()->GetScaledCapsuleHalfHeight()), FRotator(0.f, -90.f, 0.f));
	}
	Locomotion = LoadObject<UBlendSpace>(nullptr, *(Base + TEXT("BS_Locomotion.BS_Locomotion")));
	RestoreLocomotion();
}

const TCHAR* APopEnemy::StateName() const
{
	static const TCHAR* N[] = {TEXT("Idle"), TEXT("Chase"), TEXT("Attack"), TEXT("Hurt"), TEXT("Downed"), TEXT("Dead")};
	return N[(int32)State];
}

void APopEnemy::RestoreLocomotion()
{
	if (Locomotion)
	{
		GetMesh()->PlayAnimation(Locomotion, true);
	}
}

APawn* APopEnemy::Target() const
{
	return UGameplayStatics::GetPlayerPawn(this, 0);
}

void APopEnemy::SetState(EPopEnemyState S, int32 Clip, bool bLoop)
{
	if (State != S)
	{
		UE_LOG(LogTemp, Display, TEXT("PopEnemy %s: %s -> %s (health %.0f)"), *GetName(), StateName(),
			(S == EPopEnemyState::Idle ? TEXT("Idle") : S == EPopEnemyState::Chase ? TEXT("Chase") : S == EPopEnemyState::Attack ? TEXT("Attack")
			: S == EPopEnemyState::Hurt ? TEXT("Hurt") : S == EPopEnemyState::Downed ? TEXT("Downed") : TEXT("Dead")), Health);
	}
	State = S;
	StateTime = 0.f;
	bHitDone = false;
	StateLength = Clip >= 0 ? PopAnim::Play(GetMesh(), *CharacterName, Clip, bLoop) : 0.f;
	if (Clip < 0)
	{
		RestoreLocomotion();
	}
}

float APopEnemy::TakeDamage(float Damage, const FDamageEvent& Event, AController* Instigator, AActor* Causer)
{
	if (State == EPopEnemyState::Downed || State == EPopEnemyState::Dead)
	{
		return 0.f;
	}
	Health -= Damage;
	if (Causer)
	{
		const FVector Away = (GetActorLocation() - Causer->GetActorLocation()).GetSafeNormal2D();
		LaunchCharacter(Away * 250.f, true, false);
	}
	if (Health <= 0.f)
	{
		Health = 0.f;
		GetCharacterMovement()->StopMovementImmediately();
		SetState(EPopEnemyState::Downed, ClipDown);
	}
	else
	{
		SetState(EPopEnemyState::Hurt, ClipHurt);
	}
	return Damage;
}

bool APopEnemy::Absorb()
{
	if (State != EPopEnemyState::Downed)
	{
		return false;
	}
	SetState(EPopEnemyState::Dead);
	UE_LOG(LogTemp, Display, TEXT("PopEnemy %s absorbed"), *GetName());
	SetActorEnableCollision(false);
	SetLifeSpan(0.1f);
	return true;
}

void APopEnemy::Tick(float Dt)
{
	Super::Tick(Dt);
	if (const UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>(); RS && RS->IsRewinding())
	{
		return;
	}
	StateTime += Dt;
	Cooldown = FMath::Max(0.f, Cooldown - Dt);
	APawn* T = Target();
	const float Dist = T ? FVector::Dist2D(T->GetActorLocation(), GetActorLocation()) : 1e9f;
	switch (State)
	{
	case EPopEnemyState::Idle:
		if (Dist < SightRange) SetState(EPopEnemyState::Chase);
		break;
	case EPopEnemyState::Chase:
		if (Dist > SightRange * 1.3f) { SetState(EPopEnemyState::Idle); break; }
		if (Dist < AttackRange && Cooldown <= 0.f)
		{
			SetActorRotation((T->GetActorLocation() - GetActorLocation()).GetSafeNormal2D().Rotation());
			SetState(EPopEnemyState::Attack, FMath::RandBool() ? ClipAttackA : ClipAttackB);
			break;
		}
		if (Dist > AttackRange * 0.8f)
		{
			AddMovementInput((T->GetActorLocation() - GetActorLocation()).GetSafeNormal2D(), 1.f);
		}
		break;
	case EPopEnemyState::Attack:
		// the hit lands 40% into the swing
		if (!bHitDone && StateTime > StateLength * 0.4f)
		{
			bHitDone = true;
			if (T && Dist < AttackRange + 40.f)
			{
				UGameplayStatics::ApplyDamage(T, AttackDamage, GetController(), this, UDamageType::StaticClass());
			}
		}
		if (StateTime >= FMath::Max(StateLength, 0.6f))
		{
			Cooldown = AttackCooldown;
			SetState(EPopEnemyState::Chase);
		}
		break;
	case EPopEnemyState::Hurt:
		if (StateTime >= FMath::Max(FMath::Min(StateLength, 0.7f), 0.3f)) SetState(EPopEnemyState::Chase);
		break;
	case EPopEnemyState::Downed:
		if (StateTime >= DownedTime)
		{
			Health = MaxHealth * 0.5f; // not stabbed: the sand reforms the creature
			SetState(EPopEnemyState::Chase);
		}
		break;
	default:
		break;
	}
	if (State == EPopEnemyState::Chase || State == EPopEnemyState::Idle)
	{
		if (UAnimSingleNodeInstance* A = GetMesh()->GetSingleNodeInstance())
		{
			A->SetBlendSpacePosition(FVector(GetVelocity().Size2D(), 0.f, 0.f));
		}
	}
}
