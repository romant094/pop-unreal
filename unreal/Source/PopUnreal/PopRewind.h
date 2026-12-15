// Dagger of Time: rewind (Phase 3.3). Every actor with a UPopRewindComponent records its state (transform, velocity,
// animation position) at a fixed rate into a ring buffer; while the player holds Rewind the world subsystem plays
// all histories backwards, consuming sand. Sand tanks: a rewind uses up one tank and lasts at most MaxRewindSeconds
// (original game: each tank allows one rewind of about 10 s). Post-process (desaturate, blur) while rewinding.
#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "Subsystems/WorldSubsystem.h"
#include "PopRewind.generated.h"

struct FPopRewindFrame
{
	FTransform Transform;
	FVector Velocity = FVector::ZeroVector;
	float AnimPosition = 0.f;
	TWeakObjectPtr<class UAnimationAsset> AnimAsset;
	bool bFalling = false;
};

UCLASS(ClassGroup = (Pop), meta = (BlueprintSpawnableComponent))
class POPUNREAL_API UPopRewindComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	UPopRewindComponent();

	void Record();
	/** Step back one frame; false when the history is empty. */
	bool StepBack();
	void BeginRewind();
	void EndRewind();
	int32 NumFrames() const { return Count; }

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type Reason) override;

private:
	TArray<FPopRewindFrame> Ring;
	int32 Head = 0;   // next write slot
	int32 Count = 0;
};

UCLASS()
class POPUNREAL_API UPopRewindSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	static constexpr float RecordHz = 30.f;
	static constexpr float HistorySeconds = 12.f;
	float MaxRewindSeconds = 10.f;
	int32 SandTanks = 2;
	int32 MaxSandTanks = 4;

	void Register(UPopRewindComponent* C) { Components.AddUnique(C); }
	void Unregister(UPopRewindComponent* C) { Components.Remove(C); }

	/** Start rewinding (needs a full tank); returns false if no sand. */
	bool StartRewind();
	void StopRewind();
	bool IsRewinding() const { return bRewinding; }
	float GetRewindTime() const { return RewindTime; }

	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override { RETURN_QUICK_DECLARE_CYCLE_STAT(UPopRewindSubsystem, STATGROUP_Tickables); }

private:
	void SetRewindLook(bool bOn);

	TArray<TWeakObjectPtr<UPopRewindComponent>> Components;
	bool bRewinding = false;
	float Accum = 0.f;
	float RewindTime = 0.f;
	TWeakObjectPtr<class APostProcessVolume> Look;
};
