#include "PopEnemy.h"

#include "Animation/AnimSingleNodeInstance.h"
#include "Animation/BlendSpace.h"
#include "Components/CapsuleComponent.h"
#include "Engine/DamageEvents.h"
#include "EngineUtils.h"
#include "Dom/JsonObject.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "Kismet/GameplayStatics.h"
#include "PopAnim.h"
#include "PopCharacter.h"
#include "PopParticles.h"
#include "PopRewind.h"

namespace
{
	// Shared kit layout of the sand creatures and guards (tools/ue_characters.py): attacks 050/120, hit 023, death 007
	constexpr int32 ClipHurt = 23, ClipDown = 7;

	// Enemy types released by the level spawners (links ACT_<type>). Speeds from the clips' root motion; health and
	// damage scale with the creature's size / rank; damage tuned so two attackers (attack tokens) take ~10 s to
	// kill a Prince who does not defend (the original values live in AI scripts not decoded yet).
	struct FPopEnemyType { const TCHAR* Name; float Health, Damage, Speed; int32 AttackA, AttackB; float Radius, Half; bool bFlying;
		int32 Hurt = 23, Down = 7, Block = -1; bool bBoss = false; };
	const FPopEnemyType EnemyTypes[] = {
		{TEXT("SandMan_01"), 60.f, 8.f, 188.f, 50, 120, 38.f, 92.f, false},
		{TEXT("SandMan_02"), 60.f, 8.f, 188.f, 50, 120, 38.f, 92.f, false},
		{TEXT("SandMan_03"), 60.f, 8.f, 188.f, 50, 120, 38.f, 92.f, false},
		{TEXT("SandWarrior_01"), 90.f, 11.f, 216.f, 120, 120, 40.f, 95.f, false},
		{TEXT("SandGuard_02"), 90.f, 11.f, 216.f, 120, 120, 40.f, 95.f, false},
		{TEXT("SandForgeron_01"), 100.f, 12.f, 216.f, 120, 120, 42.f, 95.f, false},
		{TEXT("SandCourtesan_01"), 50.f, 7.f, 183.f, 120, 120, 36.f, 90.f, false},
		{TEXT("SandEunuch_01"), 80.f, 10.f, 219.f, 120, 120, 42.f, 95.f, false},
		{TEXT("SandHero_01"), 150.f, 14.f, 217.f, 120, 120, 42.f, 98.f, false},
		{TEXT("SandKing"), 200.f, 18.f, 217.f, 120, 120, 45.f, 100.f, false},
		{TEXT("IndianMan_01"), 50.f, 7.f, 300.f, 120, 120, 36.f, 90.f, false},
		{TEXT("IndianGuard_01"), 70.f, 9.f, 300.f, 120, 120, 38.f, 92.f, false},
		{TEXT("SandScarabe"), 10.f, 3.f, 96.f, -1, -1, 20.f, 20.f, false},   // swarm: bites on contact
		{TEXT("SandBird_01"), 30.f, 6.f, 200.f, 1, 1, 30.f, 40.f, true},     // flies, dives at the Prince
		// boss (AI Vizier_Boss): attacks 24 / 25 (Fight_Attack_Close), stun 43 as hit reaction, death 45, defend 35
		{TEXT("Vizier"), 400.f, 15.f, 150.f, 24, 25, 40.f, 95.f, false, 43, 45, 35, true},
	};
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
	FString Base = FString::Printf(TEXT("/Game/Pop/Characters/%s/"), *CharacterName);
	USkeletalMesh* SK = LoadObject<USkeletalMesh>(nullptr, *(Base + TEXT("SK_") + CharacterName + TEXT(".SK_") + CharacterName), nullptr, LOAD_Quiet | LOAD_NoWarn);
	if (!SK)
	{
		UE_LOG(LogTemp, Display, TEXT("PopEnemy type %s not imported, using SandMan_01"), *CharacterName);
		CharacterName = TEXT("SandMan_01");
		Base = TEXT("/Game/Pop/Characters/SandMan_01/");
		SK = LoadObject<USkeletalMesh>(nullptr, TEXT("/Game/Pop/Characters/SandMan_01/SK_SandMan_01.SK_SandMan_01"));
	}
	for (const FPopEnemyType& T : EnemyTypes)
	{
		if (CharacterName == T.Name)
		{
			MaxHealth = T.Health;
			AttackDamage = T.Damage;
			AttackA = T.AttackA;
			AttackB = T.AttackB;
			HurtClip = T.Hurt;
			DownClip = T.Down;
			BlockClip = T.Block;
			bBoss = T.bBoss;
			bFlying = T.bFlying;
			GetCharacterMovement()->MaxWalkSpeed = T.Speed;
			GetCharacterMovement()->MaxFlySpeed = T.Speed;
			GetCapsuleComponent()->SetCapsuleSize(T.Radius, T.Half);
			AttackRange = FMath::Max(120.f, T.Radius * 2.f + 90.f);
			break;
		}
	}
	if (bFlying)
	{
		GetCharacterMovement()->SetMovementMode(MOVE_Flying);
	}
	Health = MaxHealth;
	if (SK)
	{
		GetMesh()->SetSkeletalMeshAsset(SK);
		GetMesh()->SetRelativeLocationAndRotation(FVector(0.f, 0.f, -GetCapsuleComponent()->GetScaledCapsuleHalfHeight()), FRotator(0.f, -90.f, 0.f));
	}
	Locomotion = LoadObject<UBlendSpace>(nullptr, *(Base + TEXT("BS_Locomotion.BS_Locomotion")));
	RestoreLocomotion();
}

const TCHAR* APopEnemy::StateName() const
{
	static const TCHAR* N[] = {TEXT("Idle"), TEXT("Chase"), TEXT("Attack"), TEXT("Hurt"), TEXT("Downed"), TEXT("Dead"), TEXT("Frozen")};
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
	if (S == EPopEnemyState::Dead && State != EPopEnemyState::Dead)
	{
		// the level's sand-creature death particles (PAG_Sandman_Death*, tools/particles.py) at the body
		const FString Key = APopParticleEmitter::Find(TEXT("PAG_Sandman_Death"), UGameplayStatics::GetCurrentLevelName(this));
		APopParticleEmitter::Spawn(GetWorld(), Key, GetActorLocation(), true);
	}
	if (State != S)
	{
		UE_LOG(LogTemp, Display, TEXT("PopEnemy %s: %s -> %s (health %.0f)"), *GetName(), StateName(),
			(S == EPopEnemyState::Idle ? TEXT("Idle") : S == EPopEnemyState::Chase ? TEXT("Chase") : S == EPopEnemyState::Attack ? TEXT("Attack")
			: S == EPopEnemyState::Hurt ? TEXT("Hurt") : S == EPopEnemyState::Downed ? TEXT("Downed") : S == EPopEnemyState::Frozen ? TEXT("Frozen") : TEXT("Dead")), Health);
	}
	if (State != S)
	{
		if (S == EPopEnemyState::Attack && FMath::FRand() < 0.6f) PlayVoice(TEXT("attack"));
		else if (S == EPopEnemyState::Hurt) PlayVoice(TEXT("hurt"));
		else if (S == EPopEnemyState::Downed) PlayVoice(TEXT("death"));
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
	if (State == EPopEnemyState::Frozen)
	{
		// frozen creatures shatter under the sword
		GetMesh()->bPauseAnims = false;
		SetState(EPopEnemyState::Dead);
		UE_LOG(LogTemp, Display, TEXT("PopEnemy %s shattered"), *GetName());
		PlayVoice(TEXT("death"));
		SetActorEnableCollision(false);
		SetLifeSpan(0.1f);
		return Damage;
	}
	// defend (Vizier_Boss_bhv_Fight_Defend, clip 35): frontal hits are parried half of the time while not attacking
	if (BlockClip >= 0 && Causer && State != EPopEnemyState::Attack && FMath::FRand() < 0.5f &&
		FVector::DotProduct(GetActorForwardVector(), (Causer->GetActorLocation() - GetActorLocation()).GetSafeNormal2D()) > 0.3f)
	{
		SetState(EPopEnemyState::Hurt, BlockClip);
		UE_LOG(LogTemp, Display, TEXT("PopEnemy %s blocks"), *GetName());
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
		SetState(EPopEnemyState::Downed, DownClip);
	}
	else
	{
		SetState(EPopEnemyState::Hurt, HurtClip);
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

void APopEnemy::PlayVoice(const TCHAR* Kind)
{
	// voices per enemy type (Config/PopCreatureSounds.json, tools/sound_tables.py), loaded once
	static TSharedPtr<FJsonObject> Table;
	static bool bLoaded = false;
	if (!bLoaded)
	{
		bLoaded = true;
		FString Text;
		if (FFileHelper::LoadFileToString(Text, *(FPaths::ProjectConfigDir() / TEXT("PopCreatureSounds.json"))))
		{
			FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Table);
		}
	}
	const TSharedPtr<FJsonObject>* Obj = nullptr;
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (!Table.IsValid() || !Table->TryGetObjectField(CharacterName, Obj) || !(*Obj)->TryGetArrayField(Kind, List) || List->IsEmpty())
	{
		return;
	}
	const FString Path = (*List)[FMath::RandRange(0, List->Num() - 1)]->AsString();
	if (USoundBase* Snd = LoadObject<USoundBase>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn))
	{
		UGameplayStatics::PlaySoundAtLocation(this, Snd, GetActorLocation(), 0.8f, FMath::FRandRange(0.95f, 1.05f));
	}
}

void APopEnemy::Freeze(float Seconds)
{
	if (State == EPopEnemyState::Dead || State == EPopEnemyState::Downed)
	{
		return;
	}
	GetCharacterMovement()->StopMovementImmediately();
	State = EPopEnemyState::Frozen;
	StateTime = 0.f;
	StateLength = Seconds;
	GetMesh()->bPauseAnims = true;
	UE_LOG(LogTemp, Display, TEXT("PopEnemy %s frozen for %.0f s"), *GetName(), Seconds);
}

bool APopEnemy::AttackSlotFree() const
{
	int32 Attacking = 0;
	for (TActorIterator<APopEnemy> It(GetWorld()); It; ++It)
	{
		if (*It != this && It->State == EPopEnemyState::Attack) ++Attacking;
	}
	return Attacking < MaxAttackers;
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
		if (Dist < AttackRange && Cooldown <= 0.f && !AttackSlotFree())
		{
			// attack tokens: the others wait their turn at a distance, as in the original fights
			const FVector Away = (GetActorLocation() - T->GetActorLocation()).GetSafeNormal2D();
			if (Dist < AttackRange * 1.6f) AddMovementInput(Away, 0.4f);
			break;
		}
		if (Dist < AttackRange && Cooldown <= 0.f)
		{
			SetActorRotation((T->GetActorLocation() - GetActorLocation()).GetSafeNormal2D().Rotation());
			SetState(EPopEnemyState::Attack, FMath::RandBool() ? AttackA : AttackB);
			break;
		}
		if (bFlying)
		{
			// hover 1.5 m above the Prince's head height, come down to strike
			const FVector Goal = T->GetActorLocation() + FVector(0.f, 0.f, Dist > AttackRange * 1.5f ? 150.f : 20.f);
			AddMovementInput((Goal - GetActorLocation()).GetSafeNormal(), 1.f);
		}
		else if (Dist > AttackRange * 0.8f)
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
	case EPopEnemyState::Frozen:
		if (StateTime >= StateLength)
		{
			GetMesh()->bPauseAnims = false;
			SetState(EPopEnemyState::Chase);
		}
		break;
	case EPopEnemyState::Downed:
		if (StateTime >= DownedTime && !bBoss) // a defeated boss stays down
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
