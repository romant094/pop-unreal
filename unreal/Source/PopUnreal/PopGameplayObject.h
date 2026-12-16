// Level gameplay objects (Phase 3.5), placed by tools/ue_gameplay.py from extracted/gameplay/<world>.json (objects
// with an AI instance, classified by AI model and name). The object drives its imported visual and collision actors,
// found by tag "obj:<ObjectName>"; links (other objects' names from the AI instance variables) say which door a plate
// or lever opens. Motion patterns of traps are approximations (the original timing lives in their AI scripts).
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "PopGameplayObject.generated.h"

UENUM()
enum class EPopObjectKind : uint8 { None, Breakable, Spikes, Blade, Saw, HurtZone, KillZone, Door, Plate, Lever, Portal, Checkpoint, Pole, Spawner, Ladder, Column, Rope, Tutorial, PushBlock, Fountain, SandCloud, FallingGround, CutZone, ScriptedEvent, Volley };

UCLASS()
class POPUNREAL_API APopGameplayObject : public AActor
{
	GENERATED_BODY()

public:
	APopGameplayObject();
	virtual void Tick(float Dt) override;
	virtual float TakeDamage(float Damage, const FDamageEvent& Event, AController* Instigator, AActor* Causer) override;

	/** Plates / levers call this on their linked objects; doors open. */
	void Activate(AActor* By);
	/** Triangle near a lever. */
	bool Interact(AActor* By);

	UPROPERTY(EditAnywhere, Category = "Pop") EPopObjectKind Kind = EPopObjectKind::None;
	UPROPERTY(EditAnywhere, Category = "Pop") FString ObjectName;
	UPROPERTY(EditAnywhere, Category = "Pop") TArray<FString> Links;
	/** Half size of the trigger / damage volume (cm). */
	UPROPERTY(EditAnywhere, Category = "Pop") FVector Extent = FVector(100.f);
	/** Portal: map to open. */
	UPROPERTY(EditAnywhere, Category = "Pop") FString TargetMap;
	UPROPERTY(EditAnywhere, Category = "Pop") float Damage = 20.f;
	UPROPERTY(EditAnywhere, Category = "Pop") float Period = 3.f;
	/** Traps: start delay in seconds (puts the traps of a row out of step; tools/trap_timings.py). */
	UPROPERTY(EditAnywhere, Category = "Pop") float Phase = 0.f;
	/** Spawner: sand creatures released when the player comes within Extent. */
	UPROPERTY(EditAnywhere, Category = "Pop") int32 SpawnCount = 2;
	/** Tutorial: topic (object name after TUT_), see PopTutorial.h. */
	UPROPERTY(EditAnywhere, Category = "Pop") FString Hint;
	/** Spawner: enemy types (character names, from the spawner's ACT_<type> links), used in turn. */
	UPROPERTY(EditAnywhere, Category = "Pop") TArray<FString> SpawnTypes;
	/** Cut-scene shots this object plays when it acts (CAMCUT cameras, expanded from CAMCUTMAN managers). */
	UPROPERTY(EditAnywhere, Category = "Pop") TArray<FString> CutShots;
	/** Play CutShots: the view moves to each camera (tag "cam:<name>", length "camdur:<s>") and back. */
	void PlayCuts();
	/** Scripted event (GenericScriptedEvent / sector trigger): play the recorded clip of every linked scene object
	(SkeletalMeshActor tagged "scene:<link>", "clip:<act>") and switch the collision of its pieces off. */
	void PlayScene();
	/** Volley (AI PR01_060_ArrowsHail): target point (cm), start distance (cm), spread (cm), projectile mesh. */
	UPROPERTY(EditAnywhere, Category = "Pop") FVector VolleyTarget = FVector::ZeroVector;
	UPROPERTY(EditAnywhere, Category = "Pop") float VolleyDistance = 10000.f;
	UPROPERTY(EditAnywhere, Category = "Pop") float VolleySpread = 0.f;
	UPROPERTY(EditAnywhere, Category = "Pop") FString ProjectileMesh;
	/** Falling ground: seconds of shaking before a touched group falls. */
	UPROPERTY(EditAnywhere, Category = "Pop") float ShakeTime = 0.8f;

	/** Climbables (Pole bar, Ladder, Column, Rope; tools/climbables.py): world segment, A = bottom / end, B = top /
	other end (cm). Zero = poles take the longest horizontal axis of their visual. */
	UPROPERTY(EditAnywhere, Category = "Pop") FVector SegA = FVector::ZeroVector;
	UPROPERTY(EditAnywhere, Category = "Pop") FVector SegB = FVector::ZeroVector;
	/** Climbables: radius of the pole / column / rope, half width of a ladder (cm). */
	UPROPERTY(EditAnywhere, Category = "Pop") float Radius = 10.f;

	/** Pole / climbable segment (valid after BeginPlay). */
	bool GetPoleSegment(FVector& A, FVector& B) const;
	/** Push block: world bounds of its visual (valid after BeginPlay). */
	FBox GetBlockBounds() const { return BlockBounds.ShiftBy(PushOffset); }
	/** Push block: move by Delta if nothing is in the way (level collision); returns true if moved. */
	bool TryMove(const FVector& Delta, const AActor* Ignore);
	/** Play the object's sounds from the game data (door opens, lever, plate, breakable). */
	void PlaySounds();
	/** Rope: swing the visual about its anchor (SegB). */
	void SetPivotRotation(const FVector& Pivot, const FQuat& Q);

protected:
	virtual void BeginPlay() override;

private:
	UFUNCTION() void OnEndOverlap(UPrimitiveComponent* Comp, AActor* Other, UPrimitiveComponent* OtherComp, int32 Index);
	UFUNCTION() void OnOverlap(UPrimitiveComponent* Comp, AActor* Other, UPrimitiveComponent* OtherComp, int32 Index, bool bSweep, const FHitResult& Hit);
	void HurtOverlapping();
	void SetDrivenOffset(const FVector& Offset, const FRotator& Rot);

	UPROPERTY(VisibleAnywhere) TObjectPtr<class UBoxComponent> Volume;
	TArray<TWeakObjectPtr<AActor>> Driven;       // visual + collision actors of this object
	TArray<FTransform> DrivenStart;
	float Time = 0.f;
	float HurtCooldown = 0.f;
	float OpenAlpha = 0.f;
	bool bOpening = false;
	bool bUsed = false;
	bool bArmed = false;   // portals: armed once the player is seen outside (arrival lands inside the return portal)
	float DoorHeight = 300.f;
	FVector PoleA = FVector::ZeroVector, PoleB = FVector::ZeroVector;
	FBox BlockBounds = FBox(ForceInit);
	// falling ground (AI model IO_BreakableGround): pieces = Links, grouped by name (BlocA_00.. = group BlocA); a group
	// shakes when the Prince stands on one of its pieces, then falls with gravity and disappears
	struct FFallPiece { TArray<TWeakObjectPtr<AActor>> Actors; TArray<FTransform> Start; TArray<bool> Hidden; FBox Bounds = FBox(ForceInit); FRotator Spin; };
	struct FFallGroup { TArray<int32> Pieces; int32 State = 0; float T = 0.f; float Drop = 0.f, Vz = 0.f; };
	TArray<FFallPiece> FallPieces;
	TArray<FFallGroup> FallGroups;
	void FallingTick(float Dt);
	struct FShot { TWeakObjectPtr<AActor> Actor; FVector From, To; float T = 0.f; };
	TArray<FShot> Shots;
	float NextShot = 0.f;
	void VolleyTick(float Dt);
	void InitFalling();
	FVector PushOffset = FVector::ZeroVector;
	bool bPoleValid = false;
};
