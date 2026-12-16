#include "PopGameplayObject.h"

#include "Components/AudioComponent.h"
#include "Components/BoxComponent.h"
#include "Sound/AmbientSound.h"
#include "Engine/DamageEvents.h"
#include "EngineUtils.h"
#include "GameFramework/Character.h"
#include "Kismet/GameplayStatics.h"
#include "PopCharacter.h"
#include "PopEnemy.h"
#include "PopGameInstance.h"
#include "PopHud.h"
#include "PopTutorial.h"
#include "PopRewind.h"

APopGameplayObject::APopGameplayObject()
{
	PrimaryActorTick.bCanEverTick = true;
	Volume = CreateDefaultSubobject<UBoxComponent>(TEXT("Volume"));
	RootComponent = Volume;
	Volume->SetCollisionProfileName(TEXT("OverlapAllDynamic"));
	Volume->SetGenerateOverlapEvents(true);
}

void APopGameplayObject::BeginPlay()
{
	Super::BeginPlay();
	Volume->SetBoxExtent(Extent);
	if (Kind == EPopObjectKind::Ladder || Kind == EPopObjectKind::Column || Kind == EPopObjectKind::Rope)
	{
		Volume->SetCollisionEnabled(ECollisionEnabled::NoCollision); // found by the traversal code, no trigger
	}
	Volume->OnComponentBeginOverlap.AddDynamic(this, &APopGameplayObject::OnOverlap);
	Volume->OnComponentEndOverlap.AddDynamic(this, &APopGameplayObject::OnEndOverlap);
	const FName Tag(*(TEXT("obj:") + ObjectName));
	FBox Bounds(ForceInit);
	if (!SegA.Equals(SegB))
	{
		PoleA = SegA;
		PoleB = SegB;
		bPoleValid = true;
	}
	// ladders / columns are parts of static level geometry: nothing to drive
	const bool bDrives = Kind != EPopObjectKind::Ladder && Kind != EPopObjectKind::Column;
	for (TActorIterator<AActor> It(GetWorld()); bDrives && It; ++It)
	{
		if (It->Tags.Contains(Tag))
		{
			Driven.Add(*It);
			DrivenStart.Add(It->GetActorTransform());
			It->SetActorTickEnabled(false);
			if (USceneComponent* R = It->GetRootComponent())
			{
				R->SetMobility(EComponentMobility::Movable);
			}
			FVector O, E;
			It->GetActorBounds(false, O, E);
			if (!E.IsNearlyZero()) Bounds += FBox(O - E, O + E);
		}
	}
	BlockBounds = Bounds;
	if (Bounds.IsValid)
	{
		DoorHeight = FMath::Max(Bounds.GetSize().Z, 150.f);
		const FVector C = Bounds.GetCenter(), E = Bounds.GetExtent();
		// a horizontal pole: much longer along X or Y than tall
		if (Kind == EPopObjectKind::Pole && !bPoleValid && FMath::Max(E.X, E.Y) > 2.5f * E.Z)
		{
			const FVector Axis = E.X >= E.Y ? FVector(E.X, 0.f, 0.f) : FVector(0.f, E.Y, 0.f);
			PoleA = C - Axis;
			PoleB = C + Axis;
			bPoleValid = true;
		}
	}
	// a breakable can be hit by the sword: its volume blocks the sword query channel (Pawn)
	if (Kind == EPopObjectKind::Breakable)
	{
		Volume->SetCollisionResponseToChannel(ECC_Pawn, ECR_Overlap);
	}
}

void APopGameplayObject::SetDrivenOffset(const FVector& Offset, const FRotator& Rot)
{
	for (int32 I = 0; I < Driven.Num(); ++I)
	{
		if (AActor* A = Driven[I].Get())
		{
			const FTransform& S = DrivenStart[I];
			A->SetActorLocationAndRotation(S.GetLocation() + Offset, (Rot.Quaternion() * S.GetRotation()), false, nullptr, ETeleportType::None);
		}
	}
}

void APopGameplayObject::HurtOverlapping()
{
	TArray<AActor*> Over;
	Volume->GetOverlappingActors(Over, ACharacter::StaticClass());
	for (AActor* A : Over)
	{
		const float D = Kind == EPopObjectKind::KillZone ? 10000.f : Damage;
		UGameplayStatics::ApplyDamage(A, D, nullptr, this, UDamageType::StaticClass());
		HurtCooldown = 0.8f;
	}
}

void APopGameplayObject::Tick(float Dt)
{
	Super::Tick(Dt);
	Time += Dt;
	HurtCooldown = FMath::Max(0.f, HurtCooldown - Dt);
	switch (Kind)
	{
	case EPopObjectKind::Spikes:
	{
		// out for 40% of the period, then retracted (60 cm)
		const float Ph = FMath::Fmod(Time, Period) / Period;
		const bool bOut = Ph < 0.4f;
		SetDrivenOffset(FVector(0.f, 0.f, bOut ? 0.f : -60.f), FRotator::ZeroRotator);
		if (bOut && HurtCooldown <= 0.f) HurtOverlapping();
		break;
	}
	case EPopObjectKind::Blade:
		SetDrivenOffset(FVector::ZeroVector, FRotator(0.f, Time * 360.f / Period, 0.f));
		if (HurtCooldown <= 0.f) HurtOverlapping();
		break;
	case EPopObjectKind::Saw:
		SetDrivenOffset(GetActorForwardVector() * 150.f * FMath::Sin(Time * 2.f * PI / Period), FRotator::ZeroRotator);
		if (HurtCooldown <= 0.f) HurtOverlapping();
		break;
	case EPopObjectKind::HurtZone:
	case EPopObjectKind::KillZone:
		if (HurtCooldown <= 0.f) HurtOverlapping();
		break;
	case EPopObjectKind::Portal:
		if (!bArmed && Time > 0.5f)
		{
			TArray<AActor*> Over;
			Volume->GetOverlappingActors(Over, APopCharacter::StaticClass());
			bArmed = Over.Num() == 0;
		}
		break;
	case EPopObjectKind::Door:
		if (bOpening && OpenAlpha < 1.f)
		{
			OpenAlpha = FMath::Min(1.f, OpenAlpha + Dt / 1.5f);
			SetDrivenOffset(FVector(0.f, 0.f, DoorHeight * FMath::SmoothStep(0.f, 1.f, OpenAlpha)), FRotator::ZeroRotator);
		}
		break;
	default:
		break;
	}
}

void APopGameplayObject::OnOverlap(UPrimitiveComponent* Comp, AActor* Other, UPrimitiveComponent* OtherComp, int32 Index, bool bSweep, const FHitResult& Hit)
{
	APopCharacter* P = Cast<APopCharacter>(Other);
	if (!P)
	{
		return;
	}
	switch (Kind)
	{
	case EPopObjectKind::Plate:
		if (!bUsed)
		{
			bUsed = true;
			SetDrivenOffset(FVector(0.f, 0.f, -5.f), FRotator::ZeroRotator);
			PlaySounds();
			Activate(P);
		}
		break;
	case EPopObjectKind::Tutorial:
		if (!bUsed)
		{
			bUsed = true;
			const FText T = PopTutorial::Text(Hint, P->GetController() ? Cast<APlayerController>(P->GetController())->GetLocalPlayer() : nullptr);
			if (!T.IsEmpty() && P->GetHud())
			{
				P->GetHud()->ShowHint(T);
				UE_LOG(LogTemp, Display, TEXT("PopObject tutorial %s: %s"), *Hint, *T.ToString());
			}
		}
		break;
	case EPopObjectKind::Portal:
		if (!TargetMap.IsEmpty() && bArmed)
		{
			UE_LOG(LogTemp, Display, TEXT("PopObject portal %s -> %s"), *ObjectName, *TargetMap);
			if (UPopGameInstance* GI = Cast<UPopGameInstance>(GetGameInstance()))
			{
				GI->bHasPendingTransform = true;
				GI->PendingTransform = P->GetActorTransform();
				GI->PendingControlRotation = P->GetControlRotation();
				GI->Health = P->Health;
				if (const UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>()) GI->SandTanks = RS->SandTanks;
			}
			UGameplayStatics::OpenLevel(this, FName(*(TEXT("/Game/Maps/") + TargetMap)));
		}
		break;
	case EPopObjectKind::Checkpoint:
		UE_LOG(LogTemp, Display, TEXT("PopObject checkpoint %s"), *ObjectName);
		break;
	case EPopObjectKind::Spawner:
		if (!bUsed)
		{
			bUsed = true;
			FActorSpawnParameters SP;
			SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
			for (int32 I = 0; I < SpawnCount; ++I)
			{
				const FVector Off = FRotator(0.f, 360.f * I / FMath::Max(SpawnCount, 1), 0.f).RotateVector(FVector(150.f, 0.f, 0.f));
				const FTransform T(FRotator::ZeroRotator, GetActorLocation() + Off + FVector(0.f, 0.f, 100.f));
				if (APopEnemy* E = GetWorld()->SpawnActorDeferred<APopEnemy>(APopEnemy::StaticClass(), T, nullptr, nullptr, SP.SpawnCollisionHandlingOverride))
				{
					if (SpawnTypes.Num())
					{
						E->CharacterName = SpawnTypes[I % SpawnTypes.Num()];
					}
					E->FinishSpawning(T);
				}
			}
			UE_LOG(LogTemp, Display, TEXT("PopObject spawner %s released %d (%s)"), *ObjectName, SpawnCount, *FString::Join(SpawnTypes, TEXT(", ")));
		}
		break;
	default:
		break;
	}
}

void APopGameplayObject::OnEndOverlap(UPrimitiveComponent* Comp, AActor* Other, UPrimitiveComponent* OtherComp, int32 Index)
{
	if (Cast<APopCharacter>(Other))
	{
		bArmed = true;
	}
}

void APopGameplayObject::Activate(AActor* By)
{
	UE_LOG(LogTemp, Display, TEXT("PopObject %s activated (%d links)"), *ObjectName, Links.Num());
	for (TActorIterator<APopGameplayObject> It(GetWorld()); It; ++It)
	{
		if (*It != this && Links.Contains(It->ObjectName))
		{
			if (It->Kind == EPopObjectKind::Door)
			{
				It->bOpening = true;
				It->PlaySounds();
				UE_LOG(LogTemp, Display, TEXT("PopObject door %s opens"), *It->ObjectName);
			}
		}
	}
}

bool APopGameplayObject::TryMove(const FVector& Delta, const AActor* Ignore)
{
	if (!BlockBounds.IsValid)
	{
		return false;
	}
	const FBox B = GetBlockBounds().ShiftBy(Delta);
	FCollisionQueryParams Q(SCENE_QUERY_STAT(PopPush), false, Ignore);
	Q.AddIgnoredActor(this);
	for (const TWeakObjectPtr<AActor>& A : Driven) if (A.IsValid()) Q.AddIgnoredActor(A.Get());
	// keep a little clearance above the floor and from the walls
	const FVector E = B.GetExtent() - FVector(4.f, 4.f, 6.f);
	if (GetWorld()->OverlapAnyTestByChannel(B.GetCenter() + FVector(0.f, 0.f, 4.f), FQuat::Identity, ECC_WorldStatic, FCollisionShape::MakeBox(E), Q))
	{
		return false;
	}
	PushOffset += Delta;
	SetDrivenOffset(PushOffset, FRotator::ZeroRotator);
	return true;
}

void APopGameplayObject::PlaySounds()
{
	// the object's own sounds from the game data (AmbientSound actors tagged "snd:<ObjectName>", tools/ue_audio.py)
	const FName Tag(*(TEXT("snd:") + ObjectName));
	int32 N = 0;
	for (TActorIterator<AAmbientSound> It(GetWorld()); It; ++It)
	{
		if (It->Tags.Contains(Tag))
		{
			It->GetAudioComponent()->Play();
			++N;
		}
	}
	if (N)
	{
		UE_LOG(LogTemp, Display, TEXT("PopObject %s plays %d sound(s)"), *ObjectName, N);
	}
}

void APopGameplayObject::SetPivotRotation(const FVector& Pivot, const FQuat& Q)
{
	for (int32 I = 0; I < Driven.Num(); ++I)
	{
		if (AActor* A = Driven[I].Get())
		{
			const FTransform& S = DrivenStart[I];
			A->SetActorLocationAndRotation(Pivot + Q.RotateVector(S.GetLocation() - Pivot), Q * S.GetRotation(), false, nullptr, ETeleportType::None);
		}
	}
}

bool APopGameplayObject::GetPoleSegment(FVector& A, FVector& B) const
{
	A = PoleA;
	B = PoleB;
	return bPoleValid;
}

bool APopGameplayObject::Interact(AActor* By)
{
	if (Kind == EPopObjectKind::Fountain)
	{
		// drink: full health (the original fountains also save the game; checkpoints do that here)
		if (APopCharacter* P = Cast<APopCharacter>(By))
		{
			P->Health = P->MaxHealth;
			PlaySounds();
			UE_LOG(LogTemp, Display, TEXT("PopObject fountain %s: health restored"), *ObjectName);
			return true;
		}
		return false;
	}
	if (Kind == EPopObjectKind::SandCloud && !bUsed)
	{
		// absorb the sand cloud: sand tanks refilled, the cloud is gone
		bUsed = true;
		if (UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>())
		{
			RS->SandTanks = RS->MaxSandTanks;
		}
		for (TWeakObjectPtr<AActor>& A : Driven) if (A.IsValid()) A->SetActorHiddenInGame(true);
		PlaySounds();
		UE_LOG(LogTemp, Display, TEXT("PopObject sand cloud %s absorbed"), *ObjectName);
		return true;
	}
	if (Kind != EPopObjectKind::Lever || bUsed)
	{
		return false;
	}
	bUsed = true;
	SetDrivenOffset(FVector::ZeroVector, FRotator(0.f, 90.f, 0.f));
	PlaySounds();
	Activate(By);
	return true;
}

float APopGameplayObject::TakeDamage(float DamageAmount, const FDamageEvent& Event, AController* Instigator, AActor* Causer)
{
	if (Kind != EPopObjectKind::Breakable || bUsed)
	{
		return 0.f;
	}
	bUsed = true;
	UE_LOG(LogTemp, Display, TEXT("PopObject %s broken"), *ObjectName);
	PlaySounds();
	for (TWeakObjectPtr<AActor>& A : Driven)
	{
		if (A.IsValid())
		{
			A->SetActorHiddenInGame(true);
			A->SetActorEnableCollision(false);
		}
	}
	Volume->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	return DamageAmount;
}
