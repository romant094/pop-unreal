#include "PopRewind.h"

#include "Animation/AnimSingleNodeInstance.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/World.h"
#include "GameFramework/Character.h"
#include "GameFramework/CharacterMovementComponent.h"

UPopRewindComponent::UPopRewindComponent()
{
	PrimaryComponentTick.bCanEverTick = false; // driven by the subsystem at a fixed rate
}

void UPopRewindComponent::BeginPlay()
{
	Super::BeginPlay();
	Ring.SetNum(FMath::CeilToInt(UPopRewindSubsystem::RecordHz * UPopRewindSubsystem::HistorySeconds));
	if (UPopRewindSubsystem* S = GetWorld()->GetSubsystem<UPopRewindSubsystem>())
	{
		S->Register(this);
	}
}

void UPopRewindComponent::EndPlay(const EEndPlayReason::Type Reason)
{
	if (UPopRewindSubsystem* S = GetWorld() ? GetWorld()->GetSubsystem<UPopRewindSubsystem>() : nullptr)
	{
		S->Unregister(this);
	}
	Super::EndPlay(Reason);
}

void UPopRewindComponent::Record()
{
	AActor* A = GetOwner();
	FPopRewindFrame& F = Ring[Head];
	F.Transform = A->GetActorTransform();
	F.Velocity = A->GetVelocity();
	F.AnimAsset = nullptr;
	F.bFalling = false;
	if (const ACharacter* C = Cast<ACharacter>(A))
	{
		F.bFalling = C->GetCharacterMovement()->IsFalling();
		if (UAnimSingleNodeInstance* Anim = C->GetMesh()->GetSingleNodeInstance())
		{
			F.AnimAsset = Anim->GetAnimationAsset();
			F.AnimPosition = Anim->GetCurrentTime();
		}
	}
	Head = (Head + 1) % Ring.Num();
	Count = FMath::Min(Count + 1, Ring.Num());
}

bool UPopRewindComponent::StepBack()
{
	if (Count <= 1)
	{
		return false;
	}
	Head = (Head - 1 + Ring.Num()) % Ring.Num();
	--Count;
	const FPopRewindFrame& F = Ring[(Head - 1 + Ring.Num()) % Ring.Num()];
	AActor* A = GetOwner();
	A->SetActorTransform(F.Transform, false, nullptr, ETeleportType::TeleportPhysics);
	if (ACharacter* C = Cast<ACharacter>(A))
	{
		if (UAnimSingleNodeInstance* Anim = C->GetMesh()->GetSingleNodeInstance())
		{
			if (F.AnimAsset.IsValid() && Anim->GetAnimationAsset() != F.AnimAsset.Get())
			{
				Anim->SetAnimationAsset(F.AnimAsset.Get(), true);
			}
			Anim->SetPosition(F.AnimPosition, false);
		}
	}
	return true;
}

void UPopRewindComponent::BeginRewind()
{
	if (ACharacter* C = Cast<ACharacter>(GetOwner()))
	{
		C->GetCharacterMovement()->DisableMovement();
		if (UAnimSingleNodeInstance* Anim = C->GetMesh()->GetSingleNodeInstance())
		{
			Anim->SetPlaying(false);
		}
	}
}

void UPopRewindComponent::EndRewind()
{
	if (ACharacter* C = Cast<ACharacter>(GetOwner()))
	{
		const FPopRewindFrame& F = Ring[(Head - 1 + Ring.Num()) % Ring.Num()];
		C->GetCharacterMovement()->SetMovementMode(F.bFalling ? MOVE_Falling : MOVE_Walking);
		C->GetCharacterMovement()->Velocity = F.Velocity;
		if (UAnimSingleNodeInstance* Anim = C->GetMesh()->GetSingleNodeInstance())
		{
			Anim->SetPlaying(true);
		}
	}
}

bool UPopRewindSubsystem::StartRewind()
{
	if (bRewinding || SandTanks <= 0)
	{
		return false;
	}
	--SandTanks;
	bRewinding = true;
	RewindTime = 0.f;
	for (auto& C : Components)
	{
		if (C.IsValid()) C->BeginRewind();
	}
	SetRewindLook(true);
	UE_LOG(LogTemp, Display, TEXT("PopRewind start (tanks left %d)"), SandTanks);
	return true;
}

void UPopRewindSubsystem::StopRewind()
{
	if (!bRewinding)
	{
		return;
	}
	bRewinding = false;
	for (auto& C : Components)
	{
		if (C.IsValid()) C->EndRewind();
	}
	SetRewindLook(false);
	UE_LOG(LogTemp, Display, TEXT("PopRewind stop after %.2f s"), RewindTime);
}

void UPopRewindSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	Accum += DeltaTime;
	const float Step = 1.f / RecordHz;
	if (bRewinding)
	{
		RewindTime += DeltaTime;
		bool bStepped = false, bAny = false;
		while (Accum >= Step)
		{
			Accum -= Step;
			bStepped = true;
			for (auto& C : Components)
			{
				if (C.IsValid()) bAny |= C->StepBack();
			}
		}
		// stop at the time limit or when every history is used up
		if (RewindTime >= MaxRewindSeconds || (bStepped && !bAny))
		{
			StopRewind();
		}
		return;
	}
	while (Accum >= Step)
	{
		Accum -= Step;
		for (auto& C : Components)
		{
			if (C.IsValid()) C->Record();
		}
	}
}

void UPopRewindSubsystem::SetRewindLook(bool bOn)
{
	UWorld* W = GetWorld();
	if (!Look.IsValid() && bOn)
	{
		FActorSpawnParameters P;
		P.ObjectFlags |= RF_Transient;
		APostProcessVolume* V = W->SpawnActor<APostProcessVolume>(P);
		V->bUnbound = true;
		V->Priority = 10.f;
		FPostProcessSettings& S = V->Settings;
		S.bOverride_ColorSaturation = true;
		S.ColorSaturation = FVector4(0.35f, 0.3f, 0.25f, 1.f);
		S.bOverride_SceneColorTint = true;
		S.SceneColorTint = FLinearColor(1.f, 0.85f, 0.6f);
		S.bOverride_VignetteIntensity = true;
		S.VignetteIntensity = 0.8f;
		S.bOverride_MotionBlurAmount = true;
		S.MotionBlurAmount = 0.15f; // each rewind step is a teleport: full motion blur smears everything
		S.bOverride_SceneFringeIntensity = true;
		S.SceneFringeIntensity = 3.f;
		Look = V;
	}
	if (Look.IsValid())
	{
		Look->bEnabled = bOn;
	}
}
