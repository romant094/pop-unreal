// Parkour state machine for APopCharacter (Phase 3.2): wall run up, wall run along a wall, ledge hang / shimmy,
// climb up, drop, jump off a wall. Uses traces against the game's collision; the capsule is moved procedurally
// (CharacterMovement in flying mode) and the original Prince clips play in place (root locked).
// Clip numbers come from the Prince AI behaviours (ACTActionSet(N) = act_N): Walling 77/78/83/93-96, LedgeHang 117/118.
#pragma once

#include "CoreMinimal.h"

class APopCharacter;
class UAnimSequence;

enum class EPopTraversal : uint8 { None, WallRunUp, WallRunSide, LedgeHang, ClimbUp, WallFallBack, PoleSwing };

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
};
