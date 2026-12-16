// Parkour state machine for APopCharacter (Phase 3.2): wall run up, wall run along a wall, ledge hang / shimmy,
// climb up, drop, jump off a wall. Uses traces against the game's collision; the capsule is moved procedurally
// (CharacterMovement in flying mode) and the original Prince clips play in place (root locked).
// Clip numbers come from the Prince AI behaviours (ACTActionSet(N) = act_N): Walling 77/78/83/93-96, LedgeHang 117/118;
// context kits (Prince_ActKit*): Column 225-249, Rope 250-275, Ladder 284-321, Beam 323-346, SwingPole 348-364.
#pragma once

#include "CoreMinimal.h"

class APopCharacter;
class UAnimSequence;

enum class EPopTraversal : uint8 { None, WallRunUp, WallRunSide, LedgeHang, ClimbUp, WallFallBack, PoleSwing, Ladder, Column, Rope, PushPull };

struct FPopTraversalTuning
{
	float WallCheckDistance = 110.f;   // cm in front of the capsule
	float MinRunSpeedForWall = 200.f;  // cm/s
	float WallRunUpSpeed = 420.f;      // ~1.8 m in 0.43 s (act_077)
	float WallRunUpTime = 0.45f;
	float WallRunSideSpeed = 650.f;    // 8.7 m in 1.33 s (act_093/094)
	float WallRunSideTime = 1.33f;
	float WallRunSideArc = 110.f;      // peak height gain, cm
	float LedgeReachMin = 40.f;        // ledge top above capsule centre, cm
	float LedgeReachMax = 140.f;
	float HangOffset = 115.f;          // capsule centre below the ledge top while hanging
	float ShimmySpeed = 70.f;
	float ClimbTime = 0.9f;            // act_083
	float JumpOffSpeed = 550.f;
	float LadderUpSpeed = 125.f;       // act_286: 0.5 m in 0.4 s
	float LadderDownSpeed = 110.f;
	float ColumnUpSpeed = 100.f;       // act_236
	float ColumnSlideSpeed = 300.f;    // act_232
	float ColumnOrbitRate = 110.f;     // deg/s (act_229/230)
	float RopeUpSpeed = 145.f;         // act_256: 1.55 m in 1.07 s
	float RopeSlideSpeed = 280.f;
	float GrabReach = 65.f;            // beyond the radius, cm
	float BeamHalfWidth = 38.f;        // floor narrower than this on both sides = beam
	float BeamSpeed = 160.f;           // act_328: 1.15 m in 0.73 s
};

class FPopTraversal
{
public:
	explicit FPopTraversal(APopCharacter* InOwner) : Owner(InOwner) {}

	EPopTraversal GetState() const { return State; }
	bool IsActive() const { return State != EPopTraversal::None; }
	const TCHAR* StateName() const;

	/** Jump pressed: start a wall move (returns true) or act in the current state. */
	bool OnJump(const FVector2D& Stick);
	/** Roll / drop pressed. */
	bool OnDrop();
	/** Per frame: falling -> ledge grab; active state -> move. Stick = processed move input (camera relative). */
	void Tick(float Dt, const FVector2D& Stick, const FVector& StickWorld);
	/** Walking along a narrow beam (balance walk; the character caps speed and plays the beam clips). */
	bool IsOnBeam() const { return bOnBeam; }
	/** Block pressed next to a push block: grab it (returns true). */
	bool TryGrabPush();
	void ReleasePush();

	FPopTraversalTuning Tuning;

private:
	void Enter(EPopTraversal S, int32 Clip, bool bLoop = false);
	void Exit(bool bFall);
	bool TraceWall(const FVector& Dir, float Dist, FHitResult& Hit) const;
	bool FindLedge(const FVector& WallPoint, const FVector& WallNormal, FVector& OutTop) const;
	void PlayClip(int32 Clip, bool bLoop);

	APopCharacter* Owner;
	EPopTraversal State = EPopTraversal::None;
	float Time = 0.f;
	FVector WallNormal = FVector::ZeroVector;
	FVector RunDir = FVector::ZeroVector;
	FVector LedgeTop = FVector::ZeroVector;
	FVector StartLoc = FVector::ZeroVector;
	FVector ClimbTarget = FVector::ZeroVector;
	FVector PolePoint = FVector::ZeroVector;
	FVector PoleAxis = FVector::ZeroVector;
	bool TryGrabPole();
	float LedgeCooldown = 0.f;

	// ladder / column / rope
	bool TryGrabClimbable(const FVector& StickWorld);
	void ClimbTick(float Dt, const FVector2D& Stick, const FVector& StickWorld);
	void PlaceOnClimbable();
	void SetLoop(int32 Clip);
	void BeamTick(float Dt);
	bool NearClimbable(const FVector& Point, float Dist) const;
	void PushTick(float Dt, const FVector2D& Stick);
	TWeakObjectPtr<class APopGameplayObject> PushObj;
	TWeakObjectPtr<class APopGameplayObject> ClimbObj;
	FVector ClimbA = FVector::ZeroVector, ClimbB = FVector::ZeroVector;
	FVector FaceDir = FVector::ForwardVector; // towards the ladder / column / rope
	float ClimbRadius = 10.f;
	float ClimbZ = 0.f;          // capsule centre height
	float RopeAngle = 0.f, RopeVel = 0.f;
	float AirSpeed = 0.f;
	TWeakObjectPtr<class APopGameplayObject> LastClimbObj;
	float ReGrabTime = 0.f;
	FVector PrevLoc = FVector::ZeroVector;
	int32 CurClip = -1;
	bool bOnBeam = false;
	float BeamTime = 0.f, OffBeamTime = 0.f;
};
