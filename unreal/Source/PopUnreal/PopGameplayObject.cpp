#include "PopGameplayObject.h"

#include "Animation/AnimSequence.h"
#include "Camera/CameraActor.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/StaticMesh.h"
#include "Components/StaticMeshComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/AudioComponent.h"
#include "Components/BoxComponent.h"
#include "Sound/AmbientSound.h"
#include "Engine/DamageEvents.h"
#include "EngineUtils.h"
#include "GameFramework/Character.h"
#include "Kismet/GameplayStatics.h"
#include "PopCharacter.h"
#include "PopParticles.h"
#include "PopEnemy.h"
#include "PopGameInstance.h"
#include "PopHud.h"
#include "PopSave.h"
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
	Time = Phase; // traps of a row start out of step (start delay from the trap's AI variables)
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
	if (Kind == EPopObjectKind::FallingGround)
	{
		InitFalling();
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
	case EPopObjectKind::FallingGround:
		FallingTick(Dt);
		break;
	case EPopObjectKind::Volley:
		VolleyTick(Dt);
		break;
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
	case EPopObjectKind::ScriptedEvent:
		if (!bUsed)
		{
			bUsed = true;
			PlayScene();
			PlayCuts();
		}
		break;
	case EPopObjectKind::CutZone:
		if (!bUsed)
		{
			bUsed = true;
			PlayCuts();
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
		PopSave::SetRespawn(P);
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
			PlayCuts();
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
	PlayCuts();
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
	// a random group (bank resource type 10) has one actor per variant, tagged "rnd:<id>": one of them plays
	const FName Tag(*(TEXT("snd:") + ObjectName));
	int32 N = 0;
	TMap<FName, TArray<AAmbientSound*>> Groups;
	for (TActorIterator<AAmbientSound> It(GetWorld()); It; ++It)
	{
		if (!It->Tags.Contains(Tag))
		{
			continue;
		}
		const FName* Rnd = It->Tags.FindByPredicate([](const FName& T) { return T.ToString().StartsWith(TEXT("rnd:")); });
		if (Rnd)
		{
			Groups.FindOrAdd(*Rnd).Add(*It);
			continue;
		}
		It->GetAudioComponent()->Play();
		++N;
	}
	for (const TPair<FName, TArray<AAmbientSound*>>& G : Groups)
	{
		G.Value[FMath::RandRange(0, G.Value.Num() - 1)]->GetAudioComponent()->Play();
		++N;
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
			PopSave::Save(P);
			PlayCuts();
			if (P->GetHud()) P->GetHud()->ShowHint(FText::FromString(TEXT("Game saved")), 3.f);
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
	for (TActorIterator<APopParticleEmitter> It(GetWorld()); It; ++It) // its breakage particles (debris, dust, smoke)
	{
		if (It->bBurst && !It->bAutoFire && FVector::Dist(It->GetActorLocation(), GetActorLocation()) < 400.f)
		{
			It->Fire();
		}
	}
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

void APopGameplayObject::InitFalling()
{
	TMap<FString, int32> GroupOf;
	for (const FString& L : Links)
	{
		FFallPiece Piece;
		const FName Tag(*(TEXT("obj:") + L));
		for (TActorIterator<AActor> It(GetWorld()); It; ++It)
		{
			if (*It != this && It->Tags.Contains(Tag))
			{
				Piece.Actors.Add(*It);
				Piece.Start.Add(It->GetActorTransform());
				Piece.Hidden.Add(It->IsHidden());
				if (USceneComponent* R = It->GetRootComponent()) R->SetMobility(EComponentMobility::Movable);
				FVector O, E;
				It->GetActorBounds(false, O, E);
				if (!E.IsNearlyZero()) Piece.Bounds += FBox(O - E, O + E);
			}
		}
		if (!Piece.Bounds.IsValid)
		{
			continue; // FX generators (GEN_*) and pieces without imported actors
		}
		Piece.Spin = FRotator(FMath::FRandRange(-40.f, 40.f), FMath::FRandRange(-60.f, 60.f), FMath::FRandRange(-40.f, 40.f));
		// group = name without the trailing index (BlocA_03 -> BlocA, Passerelle_05 -> Passerelle)
		FString Key = L;
		while (Key.Len() && (FChar::IsDigit(Key[Key.Len() - 1]) || Key[Key.Len() - 1] == TEXT('_'))) Key.LeftChopInline(1);
		int32& G = GroupOf.FindOrAdd(Key, INDEX_NONE);
		if (G == INDEX_NONE) { G = FallGroups.AddDefaulted(); }
		FallGroups[G].Pieces.Add(FallPieces.Add(MoveTemp(Piece)));
	}
	UE_LOG(LogTemp, Display, TEXT("PopObject falling ground %s: %d pieces in %d groups"), *ObjectName, FallPieces.Num(), FallGroups.Num());
}

void APopGameplayObject::FallingTick(float Dt)
{
	const APawn* P = UGameplayStatics::GetPlayerPawn(this, 0);
	// rewind puts the pieces back (the original has a rewind callback, IO_BreakableGround_cb_rewind)
	if (const UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>(); RS && RS->IsRewinding())
	{
		for (FFallGroup& G : FallGroups)
		{
			if (G.State == 0) continue;
			G = FFallGroup{G.Pieces};
			for (int32 I : G.Pieces)
				for (int32 K = 0; K < FallPieces[I].Actors.Num(); ++K)
					if (AActor* Ac = FallPieces[I].Actors[K].Get())
					{
						Ac->SetActorTransform(FallPieces[I].Start[K]);
						Ac->SetActorHiddenInGame(FallPieces[I].Hidden[K]);
						Ac->SetActorEnableCollision(true);
					}
		}
		return;
	}
	for (FFallGroup& G : FallGroups)
	{
		G.T += Dt;
		if (G.State == 0 && P)
		{
			// the Prince on (or hanging from) a piece: bounds x1.03 like the original, plus standing height
			const FVector L = P->GetActorLocation();
			for (int32 I : G.Pieces)
			{
				const FBox& B = FallPieces[I].Bounds;
				const FBox Zone(B.GetCenter() - B.GetExtent() * 1.03f - FVector(30.f, 30.f, 0.f), B.GetCenter() + B.GetExtent() * 1.03f + FVector(30.f, 30.f, 140.f));
				if (Zone.IsInside(L))
				{
					G.State = 1;
					G.T = 0.f;
					UE_LOG(LogTemp, Display, TEXT("PopObject falling ground %s: group shakes"), *ObjectName);
					break;
				}
			}
		}
		else if (G.State == 1)
		{
			// shake (SPG_SetNoise), then fall
			const float A = 2.f;
			for (int32 I : G.Pieces)
			{
				FFallPiece& Pc = FallPieces[I];
				for (int32 K = 0; K < Pc.Actors.Num(); ++K)
					if (AActor* Ac = Pc.Actors[K].Get())
						Ac->SetActorLocation(Pc.Start[K].GetLocation() + FVector(FMath::FRandRange(-A, A), FMath::FRandRange(-A, A), FMath::FRandRange(-A, A)));
			}
			if (G.T > ShakeTime)
			{
				G.State = 2;
				G.T = 0.f;
				PlaySounds();
			}
		}
		else if (G.State == 2)
		{
			// Verlet fall with gravity, slow tumbling (OBJRotateLocal), gone after 3 s
			G.Vz += 980.f * Dt;
			G.Drop += G.Vz * Dt;
			for (int32 I : G.Pieces)
			{
				FFallPiece& Pc = FallPieces[I];
				for (int32 K = 0; K < Pc.Actors.Num(); ++K)
					if (AActor* Ac = Pc.Actors[K].Get())
					{
						const FTransform& S = Pc.Start[K];
						Ac->SetActorLocationAndRotation(S.GetLocation() - FVector(0.f, 0.f, G.Drop), (Pc.Spin * G.T).Quaternion() * S.GetRotation());
						if (G.T > 3.f) { Ac->SetActorHiddenInGame(true); Ac->SetActorEnableCollision(false); }
					}
			}
			if (G.T > 3.f) G.State = 3;
		}
	}
}

void APopGameplayObject::PlayCuts()
{
	static bool bPlaying = false;
	APlayerController* PC = UGameplayStatics::GetPlayerController(this, 0);
	if (bPlaying || !PC || !PC->GetPawn() || CutShots.IsEmpty())
	{
		return;
	}
	struct FCutShot { TWeakObjectPtr<AActor> Cam; float Len; };
	TArray<FCutShot> CutList;
	for (const FString& N : CutShots)
	{
		const FName Tag(*(TEXT("cam:") + N));
		for (TActorIterator<ACameraActor> It(GetWorld()); It; ++It)
		{
			if (!It->Tags.Contains(Tag)) continue;
			float Len = 2.f;
			for (const FName& T : It->Tags)
			{
				const FString S = T.ToString();
				if (S.StartsWith(TEXT("camdur:"))) Len = FCString::Atof(*S.Mid(7));
			}
			CutList.Add({*It, Len});
			break;
		}
	}
	if (CutList.IsEmpty())
	{
		return;
	}
	bPlaying = true;
	APawn* Pawn = PC->GetPawn();
	Pawn->DisableInput(PC);
	UE_LOG(LogTemp, Display, TEXT("PopObject %s plays %d cut shot(s)"), *ObjectName, CutList.Num());
	float At = 0.f;
	for (const FCutShot& Sh : CutList)
	{
		FTimerHandle H;
		GetWorldTimerManager().SetTimer(H, FTimerDelegate::CreateWeakLambda(PC, [PC, Sh]()
		{
			if (AActor* C = Sh.Cam.Get()) PC->SetViewTargetWithBlend(C, 0.4f);
		}), FMath::Max(At, 0.01f), false);
		At += Sh.Len + 0.4f;
	}
	FTimerHandle End;
	GetWorldTimerManager().SetTimer(End, FTimerDelegate::CreateWeakLambda(PC, [PC]()
	{
		if (APawn* P = PC->GetPawn())
		{
			PC->SetViewTargetWithBlend(P, 0.5f);
			P->EnableInput(PC);
		}
		bPlaying = false;
	}), At, false);
}

void APopGameplayObject::PlayScene()
{
	int32 N = 0;
	for (const FString& L : Links)
	{
		const FName SceneTag(*(TEXT("scene:") + L));
		const FName PieceTag(*(TEXT("scenepiece:") + L));
		for (TActorIterator<AActor> It(GetWorld()); It; ++It)
		{
			if (It->Tags.Contains(SceneTag))
			{
				FString Clip = TEXT("act_001");
				for (const FName& T : It->Tags)
				{
					if (T.ToString().StartsWith(TEXT("clip:"))) Clip = T.ToString().Mid(5);
				}
				const FString Name = L + Clip;
				const FString Path = FString::Printf(TEXT("/Game/Pop/Scenes/%s/SkeletalMeshes/%s.%s"), *L, *Name, *Name);
				if (USkeletalMeshComponent* C = It->FindComponentByClass<USkeletalMeshComponent>())
				{
					if (UAnimSequence* Seq = LoadObject<UAnimSequence>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn))
					{
						C->PlayAnimation(Seq, false); // holds the last frame (end pose)
						++N;
					}
				}
			}
			else if (It->Tags.Contains(PieceTag))
			{
				It->SetActorEnableCollision(false); // the original switches the pieces' collision maps off
			}
		}
	}
	UE_LOG(LogTemp, Display, TEXT("PopObject scripted event %s: %d scene object(s) play"), *ObjectName, N);
	PlaySounds();
}

void APopGameplayObject::VolleyTick(float Dt)
{
	// PR01_060_ArrowsHail: a pool of 5 projectiles, one shot every 1 / rate s (Period), aimed at the target plus one of
	// 4 offset patterns x spread, starting from the source side at the given distance; flight 4.5 s, arc 10 m
	// (launch parameters 4.5 / 10.0 of the original call)
	const APawn* P = UGameplayStatics::GetPlayerPawn(this, 0);
	for (int32 I = Shots.Num() - 1; I >= 0; --I)
	{
		FShot& S = Shots[I];
		S.T += Dt / 4.5f;
		AActor* A = S.Actor.Get();
		if (!A || S.T >= 1.f)
		{
			if (A)
			{
				// impact dust of the level's fireball explosions (GFX_FireBallExplo*_AfterSmoke)
				APopParticleEmitter::Spawn(GetWorld(), APopParticleEmitter::Find(TEXT("AfterSmoke"), UGameplayStatics::GetCurrentLevelName(this)), S.To, true);
				A->Destroy(); // explodes at the impact spot
			}
			Shots.RemoveAt(I);
			continue;
		}
		const FVector Pos = FMath::Lerp(S.From, S.To, S.T) + FVector(0.f, 0.f, 1000.f * 4.f * S.T * (1.f - S.T));
		const FVector Vel = (S.To - S.From) / 4.5f + FVector(0.f, 0.f, 1000.f * 4.f * (1.f - 2.f * S.T) / 4.5f);
		A->SetActorLocationAndRotation(Pos, FRotationMatrix::MakeFromYZ(Vel.GetSafeNormal(), FVector::UpVector).Rotator());
	}
	NextShot -= Dt;
	if (NextShot > 0.f || Shots.Num() >= 5 || !P || FVector::Dist(P->GetActorLocation(), VolleyTarget) > 15000.f)
	{
		return;
	}
	NextShot = Period;
	UStaticMesh* Mesh = LoadObject<UStaticMesh>(nullptr, *ProjectileMesh, nullptr, LOAD_Quiet | LOAD_NoWarn);
	if (!Mesh)
	{
		return;
	}
	static const FVector2D Pat[4][2] = {{{-1.f, 2.f}, {-1.5f, 3.f}}, {{1.f, 2.f}, {1.5f, 3.f}}, {{-1.f, -1.f}, {-1.5f, -2.f}}, {{1.f, -1.f}, {1.5f, -2.f}}};
	const int32 K = FMath::RandRange(0, 3);
	const FVector2D O = FMath::Lerp(Pat[K][0], Pat[K][1], FMath::FRand()) * VolleySpread;
	const FVector Spot = VolleyTarget + FVector(O.X, -O.Y, 0.f); // Jade x, y -> UE x, -y
	const FVector Dir = (GetActorLocation() - VolleyTarget).GetSafeNormal();
	FVector From = Spot + Dir * VolleyDistance + FVector(0.f, 0.f, 100.f);
	From.X = GetActorLocation().X; // the original takes the start's x from the source object
	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	if (AStaticMeshActor* A = GetWorld()->SpawnActor<AStaticMeshActor>(From, FRotator::ZeroRotator, SP))
	{
		A->SetMobility(EComponentMobility::Movable);
		A->GetStaticMeshComponent()->SetStaticMesh(Mesh);
		A->SetActorEnableCollision(false);
		Shots.Add({A, From, Spot, 0.f});
		if (ProjectileMesh.Contains(TEXT("FireBall"))) // the fireball's smoke trail (GFX_FireBall_Smoke)
		{
			APopParticleEmitter::Spawn(GetWorld(), APopParticleEmitter::Find(TEXT("GFX_FireBall_Smoke")), From, false, A);
		}
		UE_LOG(LogTemp, Display, TEXT("PopObject volley %s fires at %s"), *ObjectName, *Spot.ToCompactString());
	}
}
