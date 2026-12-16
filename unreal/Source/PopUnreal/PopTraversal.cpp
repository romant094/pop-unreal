#include "PopTraversal.h"

#include "Animation/AnimSequence.h"
#include "Components/CapsuleComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/World.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "EngineUtils.h"
#include "PopCharacter.h"
#include "PopGameplayObject.h"

namespace
{
	// Prince clips (act_N), from the AI behaviours
	constexpr int32 ClipWallRunUp = 77, ClipWallFallBack = 78, ClipClimbTop = 83;
	constexpr int32 ClipWallRunLeft = 93, ClipWallRunRight = 94;
	constexpr int32 ClipHangShimmyLeft = 117, ClipHangShimmyRight = 118, ClipHang = 107;
	constexpr int32 ClipPoleSwing = 348; // Prince_Bhv_SwingOnPole 348-350
	// context kits: 10 * clip + part + 1 selects a part of a split clip (act_NNN_P)
	constexpr int32 ClipLadderIdle = 284, ClipLadderUp = 286, ClipLadderDown = 303, ClipLadderOut = 292;
	constexpr int32 ClipColumnIdle = 228, ClipColumnUp = 236, ClipColumnSlide = 2320 + 1, ClipColumnLeft = 229, ClipColumnRight = 230, ClipColumnGrab = 225;
	constexpr int32 ClipPushIdle = 277, ClipPush = 278, ClipPull = 279; // Prince_ActKitPushPull 277-282
	constexpr int32 ClipRopeIdle = 252, ClipRopeUp = 256, ClipRopeSlide = 2570 + 2, ClipRopeGrab = 250;
}

const TCHAR* FPopTraversal::StateName() const
{
	switch (State)
	{
	case EPopTraversal::WallRunUp: return TEXT("WallRunUp");
	case EPopTraversal::WallRunSide: return TEXT("WallRunSide");
	case EPopTraversal::LedgeHang: return TEXT("LedgeHang");
	case EPopTraversal::ClimbUp: return TEXT("ClimbUp");
	case EPopTraversal::WallFallBack: return TEXT("WallFallBack");
	case EPopTraversal::PoleSwing: return TEXT("PoleSwing");
	case EPopTraversal::Ladder: return TEXT("Ladder");
	case EPopTraversal::Column: return TEXT("Column");
	case EPopTraversal::Rope: return TEXT("Rope");
	case EPopTraversal::PushPull: return TEXT("PushPull");
	default: return TEXT("None");
	}
}

void FPopTraversal::PlayClip(int32 Clip, bool bLoop)
{
	CurClip = Clip;
	FString Name;
	if (Clip >= 1000)
	{
		Name = FString::Printf(TEXT("Princeact_%03d_%d"), (Clip - 1) / 10, (Clip - 1) % 10); // part of a split clip
	}
	else
	{
		Name = FString::Printf(TEXT("Princeact_%03d"), Clip);
	}
	const FString Dir = TEXT("/Game/Pop/Characters/Prince/SkeletalMeshes/");
	UAnimSequence* Seq = LoadObject<UAnimSequence>(nullptr, *(Dir + Name + TEXT(".") + Name), nullptr, LOAD_Quiet | LOAD_NoWarn);
	if (!Seq)
	{
		// clips split in parts are named act_NNN_0, act_NNN_1 ...
		Name += TEXT("_0");
		Seq = LoadObject<UAnimSequence>(nullptr, *(Dir + Name + TEXT(".") + Name), nullptr, LOAD_Quiet | LOAD_NoWarn);
	}
	if (Seq)
	{
		Owner->GetMesh()->PlayAnimation(Seq, bLoop);
	}
}

void FPopTraversal::SetLoop(int32 Clip)
{
	if (Clip != CurClip)
	{
		PlayClip(Clip, true);
	}
}

bool FPopTraversal::TraceWall(const FVector& Dir, float Dist, FHitResult& Hit) const
{
	const FVector Start = Owner->GetActorLocation() + FVector(0.f, 0.f, 30.f);
	FCollisionQueryParams Q(SCENE_QUERY_STAT(PopWall), false, Owner);
	if (!Owner->GetWorld()->LineTraceSingleByChannel(Hit, Start, Start + Dir * (Dist + Owner->GetCapsuleComponent()->GetScaledCapsuleRadius()), ECC_Visibility, Q))
	{
		return false;
	}
	return FMath::Abs(Hit.ImpactNormal.Z) < 0.3f; // walls only
}

bool FPopTraversal::FindLedge(const FVector& WallPoint, const FVector& InWallNormal, FVector& OutTop) const
{
	const float Z = Owner->GetActorLocation().Z;
	const FVector Over = WallPoint - InWallNormal * 25.f; // just behind the wall face
	const FVector Start(Over.X, Over.Y, Z + Tuning.LedgeReachMax + 20.f);
	const FVector End(Over.X, Over.Y, Z + Tuning.LedgeReachMin);
	FHitResult Hit;
	FCollisionQueryParams Q(SCENE_QUERY_STAT(PopLedge), false, Owner);
	if (!Owner->GetWorld()->LineTraceSingleByChannel(Hit, Start, End, ECC_Visibility, Q) || Hit.bStartPenetrating || Hit.ImpactNormal.Z < 0.7f)
	{
		return false;
	}
	// room to stand on top
	FCollisionShape Cap = FCollisionShape::MakeCapsule(Owner->GetCapsuleComponent()->GetScaledCapsuleRadius(), Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight());
	const FVector StandLoc = Hit.ImpactPoint - InWallNormal * 40.f + FVector(0.f, 0.f, Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight() + 5.f);
	if (Owner->GetWorld()->OverlapAnyTestByChannel(StandLoc, FQuat::Identity, ECC_Pawn, Cap, Q))
	{
		OutTop = Hit.ImpactPoint;
		return true; // can hang, maybe not stand: climb will be refused later
	}
	OutTop = Hit.ImpactPoint;
	return true;
}

void FPopTraversal::Enter(EPopTraversal S, int32 Clip, bool bLoop)
{
	State = S;
	Time = 0.f;
	bOnBeam = false;
	BeamTime = 0.f;
	StartLoc = Owner->GetActorLocation();
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	M->SetMovementMode(MOVE_Flying);
	M->Velocity = FVector::ZeroVector;
	M->bOrientRotationToMovement = false;
	PlayClip(Clip, bLoop);
	UE_LOG(LogTemp, Display, TEXT("PopTraversal -> %s (act_%03d)"), StateName(), Clip >= 1000 ? (Clip - 1) / 10 : Clip);
}

void FPopTraversal::Exit(bool bFall)
{
	UE_LOG(LogTemp, Display, TEXT("PopTraversal %s -> None"), StateName());
	State = EPopTraversal::None;
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	M->bOrientRotationToMovement = true;
	M->SetMovementMode(bFall ? MOVE_Falling : MOVE_Walking);
	Owner->RestoreLocomotion();
	CurClip = -1;
	LedgeCooldown = 0.35f;
	if (APopGameplayObject* O = ClimbObj.Get())
	{
		O->SetPivotRotation(ClimbB, FQuat::Identity); // the rope swings back to rest (no rope physics)
		LastClimbObj = O;
		ReGrabTime = 1.2f; // not the same object again right after letting go
	}
	ClimbObj.Reset();
	RopeAngle = RopeVel = 0.f;
}

bool FPopTraversal::OnJump(const FVector2D& Stick)
{
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	switch (State)
	{
	case EPopTraversal::None:
	{
		if (!M->IsMovingOnGround() || Owner->GetVelocity().Size2D() < Tuning.MinRunSpeedForWall)
		{
			return false;
		}
		const FVector Fwd = Owner->GetVelocity().GetSafeNormal2D();
		FHitResult Hit;
		if (NearClimbable(Owner->GetActorLocation() + Fwd * Tuning.WallCheckDistance, 120.f))
		{
			return false; // plain jump: the column / rope / ladder ahead is grabbed in the air
		}
		if (TraceWall(Fwd, Tuning.WallCheckDistance, Hit) && FVector::DotProduct(-Hit.ImpactNormal.GetSafeNormal2D(), Fwd) > 0.75f)
		{
			WallNormal = Hit.ImpactNormal.GetSafeNormal2D();
			Owner->SetActorRotation((-WallNormal).Rotation());
			Enter(EPopTraversal::WallRunUp, ClipWallRunUp);
			return true;
		}
		const FVector Right = FVector::CrossProduct(FVector::UpVector, Fwd);
		for (const float Side : {1.f, -1.f})
		{
			if (TraceWall(Right * Side, Tuning.WallCheckDistance * 0.8f, Hit) && FMath::Abs(FVector::DotProduct(Hit.ImpactNormal.GetSafeNormal2D(), Fwd)) < 0.5f)
			{
				WallNormal = Hit.ImpactNormal.GetSafeNormal2D();
				RunDir = (Fwd - WallNormal * FVector::DotProduct(Fwd, WallNormal)).GetSafeNormal();
				Owner->SetActorRotation(RunDir.Rotation());
				Enter(EPopTraversal::WallRunSide, Side > 0.f ? ClipWallRunRight : ClipWallRunLeft);
				return true;
			}
		}
		return false;
	}
	case EPopTraversal::LedgeHang:
		if (Stick.Y >= -0.3f) // forward or neutral + jump: climb up
		{
			ClimbTarget = LedgeTop - WallNormal * 45.f + FVector(0.f, 0.f, Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight() + 3.f);
			FCollisionQueryParams Q(SCENE_QUERY_STAT(PopClimb), false, Owner);
			const FCollisionShape Cap = FCollisionShape::MakeCapsule(Owner->GetCapsuleComponent()->GetScaledCapsuleRadius(), Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight());
			if (!Owner->GetWorld()->OverlapAnyTestByChannel(ClimbTarget, FQuat::Identity, ECC_Pawn, Cap, Q))
			{
				Enter(EPopTraversal::ClimbUp, ClipClimbTop);
				return true;
			}
		}
		// back + jump: jump away from the wall
		Exit(true);
		M->Velocity = WallNormal * Tuning.JumpOffSpeed * 0.6f + FVector(0.f, 0.f, 420.f);
		return true;
	case EPopTraversal::PoleSwing:
		// swing off: launch across the pole (the original swings build speed; one strong swing here)
		Exit(true);
		M->Velocity = RunDir * 650.f + FVector(0.f, 0.f, 380.f);
		return true;
	case EPopTraversal::Ladder:
		// jump off backwards
		Exit(true);
		M->Velocity = -FaceDir * 420.f + FVector(0.f, 0.f, 420.f);
		Owner->SetActorRotation((-FaceDir).Rotation());
		LedgeCooldown = 0.6f;
		return true;
	case EPopTraversal::Column:
	{
		// jump off away from the column, or where the stick points (act_244-247)
		FVector Dir = -FaceDir;
		if (Stick.Size() > 0.3f && Owner->Controller)
		{
			const FRotator Yaw(0.f, Owner->Controller->GetControlRotation().Yaw, 0.f);
			const FVector W = (FRotationMatrix(Yaw).GetUnitAxis(EAxis::X) * Stick.Y + FRotationMatrix(Yaw).GetUnitAxis(EAxis::Y) * Stick.X).GetSafeNormal2D();
			if (FVector::DotProduct(W, FaceDir) < 0.3f) Dir = W; // not into the column
		}
		Exit(true);
		M->Velocity = Dir * 520.f + FVector(0.f, 0.f, 430.f);
		Owner->SetActorRotation(Dir.Rotation());
		LedgeCooldown = 0.6f;
		return true;
	}
	case EPopTraversal::Rope:
	{
		// let go with the swing's speed plus a push forward
		const float L = FMath::Max(ClimbB.Z - (ClimbZ + 70.f), 100.f);
		const FVector Tangent = FaceDir * FMath::Cos(RopeAngle) + FVector(0.f, 0.f, FMath::Sin(RopeAngle));
		Exit(true);
		M->Velocity = Tangent * RopeVel * L + FaceDir * 380.f + FVector(0.f, 0.f, 360.f);
		Owner->SetActorRotation(FaceDir.Rotation());
		LedgeCooldown = 0.6f;
		return true;
	}
	case EPopTraversal::WallRunSide:
	case EPopTraversal::WallRunUp:
		Exit(true);
		M->Velocity = WallNormal * Tuning.JumpOffSpeed + FVector(0.f, 0.f, 450.f) + RunDir * 200.f;
		Owner->SetActorRotation(WallNormal.Rotation());
		return true;
	default:
		return true;
	}
}

bool FPopTraversal::TryGrabPole()
{
	const FVector Hands = Owner->GetActorLocation() + FVector(0.f, 0.f, 95.f);
	for (TActorIterator<APopGameplayObject> It(Owner->GetWorld()); It; ++It)
	{
		FVector A, B;
		if (It->Kind != EPopObjectKind::Pole || !It->GetPoleSegment(A, B))
		{
			continue;
		}
		const FVector P = FMath::ClosestPointOnSegment(Hands, A, B);
		if (FVector::Dist(P, Hands) < 60.f)
		{
			PolePoint = P;
			PoleAxis = (B - A).GetSafeNormal();
			// face across the pole, keeping the current heading side
			FVector Across = FVector::CrossProduct(PoleAxis, FVector::UpVector);
			if (FVector::DotProduct(Across, Owner->GetActorForwardVector()) < 0.f) Across = -Across;
			RunDir = Across;
			Owner->SetActorLocationAndRotation(P - FVector(0.f, 0.f, 95.f), Across.Rotation());
			Enter(EPopTraversal::PoleSwing, ClipPoleSwing, true);
			return true;
		}
	}
	return false;
}

bool FPopTraversal::OnDrop()
{
	if (State == EPopTraversal::PoleSwing)
	{
		Exit(true);
		return true;
	}
	if (State == EPopTraversal::LedgeHang || State == EPopTraversal::Ladder || State == EPopTraversal::Column || State == EPopTraversal::Rope)
	{
		Exit(true);
		LedgeCooldown = 0.6f;
		return true;
	}
	return false;
}

void FPopTraversal::Tick(float Dt, const FVector2D& Stick, const FVector& StickWorld)
{
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	LedgeCooldown = FMath::Max(0.f, LedgeCooldown - Dt);
	ReGrabTime = FMath::Max(0.f, ReGrabTime - Dt);
	Time += Dt;
	switch (State)
	{
	case EPopTraversal::None:
	{
		// pole grab, then ledge grab while falling (or at the top of a jump) near a wall
		if (M->IsFalling() && LedgeCooldown <= 0.f && TryGrabPole())
		{
			break;
		}
		// recent horizontal air speed (a rope turns it into swing even if something stopped the capsule first)
		AirSpeed = M->IsFalling() ? FMath::Max(M->Velocity.Size2D(), AirSpeed * FMath::Exp(-3.f * Dt)) : 0.f;
		if (LedgeCooldown <= 0.f && TryGrabClimbable(StickWorld))
		{
			break;
		}
		BeamTick(Dt);
		if (M->IsFalling() && LedgeCooldown <= 0.f && M->Velocity.Z < 150.f)
		{
			const FVector Fwd = Owner->GetActorForwardVector().GetSafeNormal2D();
			FHitResult Hit;
			FVector Top;
			if (TraceWall(Fwd, 60.f, Hit) && FindLedge(Hit.ImpactPoint, Hit.ImpactNormal.GetSafeNormal2D(), Top))
			{
				WallNormal = Hit.ImpactNormal.GetSafeNormal2D();
				LedgeTop = Top;
				const FVector HangLoc = FVector(Hit.ImpactPoint.X, Hit.ImpactPoint.Y, Top.Z - Tuning.HangOffset) + WallNormal * (Owner->GetCapsuleComponent()->GetScaledCapsuleRadius() + 2.f);
				Owner->SetActorLocationAndRotation(HangLoc, (-WallNormal).Rotation());
				Enter(EPopTraversal::LedgeHang, ClipHang, true);
			}
		}
		break;
	}
	case EPopTraversal::WallRunUp:
	{
		FHitResult Hit;
		FVector Top;
		const bool bWall = TraceWall(-WallNormal, 150.f, Hit);
		// run up and close the gap to the wall (the jump can start up to WallCheckDistance away)
		const float Gap = bWall ? Hit.Distance - Owner->GetCapsuleComponent()->GetScaledCapsuleRadius() : 0.f;
		M->Velocity = FVector(0.f, 0.f, Tuning.WallRunUpSpeed) - WallNormal * FMath::Clamp(Gap * 8.f, 0.f, 600.f);
		if (bWall && FindLedge(Hit.ImpactPoint, WallNormal, Top))
		{
			LedgeTop = Top;
			const float Half = Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight();
			if (Top.Z - Tuning.HangOffset - Half < StartLoc.Z - Half + 10.f)
			{
				// low ledge: hanging would put the feet in the ground -> climb straight up
				ClimbTarget = Top - WallNormal * 45.f + FVector(0.f, 0.f, Half + 3.f);
				Enter(EPopTraversal::ClimbUp, ClipClimbTop);
				break;
			}
			const FVector HangLoc = FVector(Hit.ImpactPoint.X, Hit.ImpactPoint.Y, Top.Z - Tuning.HangOffset) + WallNormal * (Owner->GetCapsuleComponent()->GetScaledCapsuleRadius() + 2.f);
			Owner->SetActorLocation(HangLoc);
			Enter(EPopTraversal::LedgeHang, ClipHang, true);
		}
		else if (Time > Tuning.WallRunUpTime)
		{
			// no ledge in reach: push off backwards and fall (act_078), back to locomotion on landing
			Enter(EPopTraversal::WallFallBack, ClipWallFallBack);
			M->SetMovementMode(MOVE_Falling);
			M->Velocity = WallNormal * 250.f + FVector(0.f, 0.f, 80.f);
		}
		break;
	}
	case EPopTraversal::WallFallBack:
		if (M->IsMovingOnGround() || Time > 3.f)
		{
			Exit(false);
		}
		break;
	case EPopTraversal::WallRunSide:
	{
		FHitResult Hit;
		const bool bWall = TraceWall(-WallNormal, 80.f, Hit);
		if (!bWall || Time > Tuning.WallRunSideTime)
		{
			Exit(true);
			M->Velocity = RunDir * 350.f;
			break;
		}
		WallNormal = Hit.ImpactNormal.GetSafeNormal2D();
		// height follows a sine arc: up then down
		const float T = Time / Tuning.WallRunSideTime;
		const float Vz = Tuning.WallRunSideArc * PI / Tuning.WallRunSideTime * FMath::Cos(PI * T);
		M->Velocity = RunDir * Tuning.WallRunSideSpeed + FVector(0.f, 0.f, Vz) - WallNormal * 30.f;
		break;
	}
	case EPopTraversal::LedgeHang:
	{
		M->Velocity = FVector::ZeroVector;
		const FVector Side = FVector::CrossProduct(WallNormal, FVector::UpVector); // right when facing the wall
		const float S = FVector::DotProduct(StickWorld, Side);
		if (FMath::Abs(S) > 0.3f)
		{
			// shimmy only while the ledge continues
			const FVector Next = Owner->GetActorLocation() + Side * FMath::Sign(S) * 40.f;
			FHitResult Hit;
			FVector Top;
			const FVector Probe = Next - WallNormal * 10.f;
			FCollisionQueryParams Q(SCENE_QUERY_STAT(PopShimmy), false, Owner);
			if (Owner->GetWorld()->LineTraceSingleByChannel(Hit, Probe + WallNormal * 60.f, Probe - WallNormal * 80.f, ECC_Visibility, Q) &&
				FindLedge(Hit.ImpactPoint, Hit.ImpactNormal.GetSafeNormal2D(), Top) && FMath::Abs(Top.Z - LedgeTop.Z) < 30.f)
			{
				LedgeTop = Top;
				M->Velocity = Side * FMath::Sign(S) * Tuning.ShimmySpeed;
				PlayClip(S > 0.f ? ClipHangShimmyRight : ClipHangShimmyLeft, true);
			}
		}
		break;
	}
	case EPopTraversal::PoleSwing:
	{
		// hang under the pole with a gentle pendulum; the stick turns to face the other side
		const float Sw = FMath::Sin(Time * 2.5f) * 25.f;
		Owner->SetActorLocation(PolePoint - FVector(0.f, 0.f, 95.f) + RunDir * Sw);
		M->Velocity = FVector::ZeroVector;
		if (FVector::DotProduct(StickWorld, RunDir) < -0.5f)
		{
			RunDir = -RunDir;
			Owner->SetActorRotation(RunDir.Rotation());
		}
		break;
	}
	case EPopTraversal::Ladder:
	case EPopTraversal::Column:
	case EPopTraversal::Rope:
		ClimbTick(Dt, Stick, StickWorld);
		break;
	case EPopTraversal::PushPull:
		PushTick(Dt, Stick);
		break;
	case EPopTraversal::ClimbUp:
	{
		const float A = FMath::Clamp(Time / Tuning.ClimbTime, 0.f, 1.f);
		// up first, then forward onto the ledge
		const FVector Up(StartLoc.X, StartLoc.Y, ClimbTarget.Z);
		const FVector P = A < 0.6f ? FMath::Lerp(StartLoc, Up, A / 0.6f) : FMath::Lerp(Up, ClimbTarget, (A - 0.6f) / 0.4f);
		Owner->SetActorLocation(P);
		if (A >= 1.f)
		{
			Exit(false);
		}
		break;
	}
	}
}

bool FPopTraversal::TryGrabClimbable(const FVector& StickWorld)
{
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	const bool bAir = M->IsFalling();
	if (!bAir && !M->IsMovingOnGround())
	{
		return false;
	}
	const FVector Cur = Owner->GetActorLocation();
	const FVector Prev = bAir && !PrevLoc.IsZero() && FVector::Dist(PrevLoc, Cur) < 300.f ? PrevLoc : Cur;
	PrevLoc = Cur;
	const float Half = Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight();
	for (TActorIterator<APopGameplayObject> It(Owner->GetWorld()); It; ++It)
	{
		const EPopObjectKind K = It->Kind;
		FVector A, B;
		if ((K != EPopObjectKind::Ladder && K != EPopObjectKind::Column && K != EPopObjectKind::Rope) || !It->GetPoleSegment(A, B) ||
			(ReGrabTime > 0.f && LastClimbObj.Get() == *It))
		{
			continue;
		}
		// on the ground only ladders are entered by walking into them; columns and ropes need a jump
		if (!bAir && K != EPopObjectKind::Ladder)
		{
			continue;
		}
		// closest point of this frame's path to the axis (a long frame must not skip a thin rope)
		const FVector D2 = FVector(Cur.X - Prev.X, Cur.Y - Prev.Y, 0.f);
		const float T = D2.SizeSquared() > 1.f ? FMath::Clamp(FVector::DotProduct(FVector(A.X - Prev.X, A.Y - Prev.Y, 0.f), D2) / D2.SizeSquared(), 0.f, 1.f) : 1.f;
		const FVector P = FMath::Lerp(Prev, Cur, T);
		const FVector ToAxis = FVector(A.X - P.X, A.Y - P.Y, 0.f);
		const float D = ToAxis.Size();
		if (D > It->Radius + Tuning.GrabReach || P.Z < A.Z - 40.f || P.Z + 70.f > B.Z + 30.f)
		{
			continue;
		}
		const FVector Dir = D > 1.f ? ToAxis / D : Owner->GetActorForwardVector().GetSafeNormal2D();
		if (!bAir && (StickWorld.Size() < 0.3f || FVector::DotProduct(StickWorld.GetSafeNormal2D(), Dir) < 0.6f || P.Z > A.Z + Half + 60.f))
		{
			continue; // walk into the bottom of a ladder to climb it
		}
		ClimbObj = *It;
		ClimbA = A;
		ClimbB = B;
		ClimbRadius = It->Radius;
		FaceDir = Dir;
		ClimbZ = FMath::Clamp(P.Z, A.Z + Half - 30.f, B.Z - 70.f);
		RopeAngle = 0.f;
		// a rope keeps the jump's horizontal momentum as swing (angular speed = v / L)
		RopeVel = K == EPopObjectKind::Rope ? FMath::Max(FVector::DotProduct(M->Velocity, Dir), AirSpeed) / FMath::Max(B.Z - (ClimbZ + 70.f), 100.f) : 0.f;
		const EPopTraversal S = K == EPopObjectKind::Ladder ? EPopTraversal::Ladder : K == EPopObjectKind::Column ? EPopTraversal::Column : EPopTraversal::Rope;
		Enter(S, S == EPopTraversal::Ladder ? ClipLadderIdle : S == EPopTraversal::Column ? ClipColumnGrab : ClipRopeGrab, false);
		PlaceOnClimbable();
		return true;
	}
	return false;
}

void FPopTraversal::PlaceOnClimbable()
{
	const FVector Axis(ClimbA.X, ClimbA.Y, ClimbZ);
	if (State == EPopTraversal::Rope)
	{
		// hands on the rope at the current length, the body swings in the FaceDir plane about the anchor
		const float L = FMath::Max(ClimbB.Z - (ClimbZ + 70.f), 100.f);
		const FVector Hands = FVector(ClimbB.X, ClimbB.Y, ClimbB.Z) + (FaceDir * FMath::Sin(RopeAngle) - FVector::UpVector * FMath::Cos(RopeAngle)) * L;
		Owner->SetActorLocationAndRotation(Hands - FaceDir * 22.f - FVector(0.f, 0.f, 70.f), FaceDir.Rotation());
		if (APopGameplayObject* O = ClimbObj.Get())
		{
			const FVector RotAxis = FVector::CrossProduct(-FVector::UpVector, FaceDir).GetSafeNormal();
			O->SetPivotRotation(ClimbB, FQuat(RotAxis, RopeAngle));
		}
		return;
	}
	const float Off = (State == EPopTraversal::Ladder ? 8.f : ClimbRadius) + 28.f;
	Owner->SetActorLocationAndRotation(Axis - FaceDir * Off, FaceDir.Rotation());
}

void FPopTraversal::ClimbTick(float Dt, const FVector2D& Stick, const FVector& StickWorld)
{
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	M->Velocity = FVector::ZeroVector;
	const float Half = Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight();
	const float Lo = ClimbA.Z + Half - 30.f, Hi = ClimbB.Z - 70.f;
	const float Up = FMath::Abs(Stick.Y) > 0.35f ? FMath::Sign(Stick.Y) : 0.f;
	const bool bGrabbing = Time < 0.25f; // let the grab clip play
	switch (State)
	{
	case EPopTraversal::Ladder:
		if (Up > 0.f && ClimbZ >= Hi - 1.f)
		{
			// climb out at the top onto the floor behind the ladder (act_292)
			ClimbTarget = FVector(ClimbB.X, ClimbB.Y, ClimbB.Z + Half + 3.f) + FaceDir * 55.f;
			FCollisionQueryParams Q(SCENE_QUERY_STAT(PopLadderOut), false, Owner);
			const FCollisionShape Cap = FCollisionShape::MakeCapsule(Owner->GetCapsuleComponent()->GetScaledCapsuleRadius(), Half);
			FHitResult Floor;
			if (!Owner->GetWorld()->OverlapAnyTestByChannel(ClimbTarget, FQuat::Identity, ECC_Pawn, Cap, Q) &&
				Owner->GetWorld()->LineTraceSingleByChannel(Floor, ClimbTarget, ClimbTarget - FVector(0.f, 0.f, Half + 60.f), ECC_Visibility, Q))
			{
				ClimbObj.Reset();
				Enter(EPopTraversal::ClimbUp, ClipLadderOut);
				return;
			}
		}
		if (Up < 0.f && ClimbZ <= Lo + 1.f)
		{
			Exit(false); // stepped off at the bottom
			return;
		}
		ClimbZ = FMath::Clamp(ClimbZ + Up * (Up > 0.f ? Tuning.LadderUpSpeed : Tuning.LadderDownSpeed) * Dt, Lo, Hi);
		SetLoop(Up > 0.f ? ClipLadderUp : Up < 0.f ? ClipLadderDown : ClipLadderIdle);
		break;
	case EPopTraversal::Column:
	{
		const float Side = FMath::Abs(Stick.X) > 0.4f && Up == 0.f ? FMath::Sign(Stick.X) : 0.f;
		if (Side != 0.f)
		{
			// orbit around the column (Ladder_Revolve): right on the stick moves right around it
			FaceDir = FaceDir.RotateAngleAxis(-Side * Tuning.ColumnOrbitRate * Dt, FVector::UpVector);
		}
		if (Up < 0.f && ClimbZ <= Lo + 1.f)
		{
			Exit(false);
			return;
		}
		ClimbZ = FMath::Clamp(ClimbZ + (Up > 0.f ? Tuning.ColumnUpSpeed : Up < 0.f ? -Tuning.ColumnSlideSpeed : 0.f) * Dt, Lo, Hi);
		if (!bGrabbing)
			SetLoop(Up > 0.f ? ClipColumnUp : Up < 0.f ? ClipColumnSlide : Side > 0.f ? ClipColumnRight : Side < 0.f ? ClipColumnLeft : ClipColumnIdle);
		break;
	}
	case EPopTraversal::Rope:
	{
		// pendulum carrying the jump's momentum (light damping); stick up / down climbs, sideways turns around the rope
		const float L = FMath::Max(ClimbB.Z - (ClimbZ + 70.f), 100.f);
		RopeVel += (-(980.f / L) * FMath::Sin(RopeAngle) - RopeVel * 0.12f) * Dt;
		RopeAngle = FMath::Clamp(RopeAngle + RopeVel * Dt, -1.05f, 1.05f);
		const float Turn = FMath::Abs(Stick.X) > 0.5f && Up == 0.f ? Stick.X : 0.f;
		FaceDir = FaceDir.RotateAngleAxis(Turn * 90.f * Dt, FVector::UpVector);
		const float Climb = Up;
		ClimbZ = FMath::Clamp(ClimbZ + (Climb > 0.f ? Tuning.RopeUpSpeed : Climb < 0.f ? -Tuning.RopeSlideSpeed : 0.f) * Dt, Lo, Hi);
		if (Climb < 0.f && ClimbZ <= Lo + 1.f)
		{
			Exit(true); // slid off the end
			return;
		}
		if (!bGrabbing)
			SetLoop(Climb > 0.f ? ClipRopeUp : Climb < 0.f ? ClipRopeSlide : ClipRopeIdle);
		break;
	}
	default:
		break;
	}
	PlaceOnClimbable();
}

void FPopTraversal::BeamTick(float Dt)
{
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	bool bNarrow = false;
	if (M->IsMovingOnGround())
	{
		const FVector P = Owner->GetActorLocation();
		const float Half = Owner->GetCapsuleComponent()->GetScaledCapsuleHalfHeight();
		const FVector V = Owner->GetVelocity().GetSafeNormal2D();
		const FVector Fwd = V.IsNearlyZero() ? Owner->GetActorForwardVector().GetSafeNormal2D() : V;
		const FVector Right = FVector::CrossProduct(FVector::UpVector, Fwd);
		FCollisionQueryParams Q(SCENE_QUERY_STAT(PopBeam), false, Owner);
		bNarrow = true;
		for (const float S : {1.f, -1.f})
		{
			const FVector Start = P + Right * S * Tuning.BeamHalfWidth - FVector(0.f, 0.f, Half - 15.f);
			FHitResult Hit;
			if (Owner->GetWorld()->LineTraceSingleByChannel(Hit, Start, Start - FVector(0.f, 0.f, 90.f), ECC_Visibility, Q))
			{
				bNarrow = false; // floor (or a wall) beside the feet
				break;
			}
		}
	}
	BeamTime = bNarrow ? BeamTime + Dt : 0.f;
	OffBeamTime = bNarrow ? 0.f : OffBeamTime + Dt;
	if (!bOnBeam && BeamTime > 0.2f)
	{
		bOnBeam = true;
		UE_LOG(LogTemp, Display, TEXT("PopTraversal beam on"));
	}
	else if (bOnBeam && OffBeamTime > 0.15f)
	{
		bOnBeam = false;
		UE_LOG(LogTemp, Display, TEXT("PopTraversal beam off"));
	}
}

bool FPopTraversal::NearClimbable(const FVector& Point, float Dist) const
{
	for (TActorIterator<APopGameplayObject> It(Owner->GetWorld()); It; ++It)
	{
		FVector A, B;
		if ((It->Kind == EPopObjectKind::Ladder || It->Kind == EPopObjectKind::Column || It->Kind == EPopObjectKind::Rope) && It->GetPoleSegment(A, B) &&
			FVector::Dist2D(Point, A) < It->Radius + Dist && Point.Z > A.Z - 100.f && Point.Z < B.Z + 50.f)
		{
			return true;
		}
	}
	return false;
}

bool FPopTraversal::TryGrabPush()
{
	if (State != EPopTraversal::None || !Owner->GetCharacterMovement()->IsMovingOnGround())
	{
		return false;
	}
	const FVector P = Owner->GetActorLocation();
	const float R = Owner->GetCapsuleComponent()->GetScaledCapsuleRadius();
	for (TActorIterator<APopGameplayObject> It(Owner->GetWorld()); It; ++It)
	{
		if (It->Kind != EPopObjectKind::PushBlock)
		{
			continue;
		}
		const FBox B = It->GetBlockBounds();
		if (!B.IsValid || B.ComputeSquaredDistanceToPoint(FVector(P.X, P.Y, FMath::Clamp(P.Z, B.Min.Z, B.Max.Z))) > FMath::Square(R + 45.f))
		{
			continue;
		}
		// push along the block face the Prince stands at (dominant horizontal axis from the block centre)
		const FVector D = P - B.GetCenter();
		const FVector E = B.GetExtent();
		FVector Normal = FMath::Abs(D.X) / FMath::Max(E.X, 1.f) > FMath::Abs(D.Y) / FMath::Max(E.Y, 1.f) ? FVector(FMath::Sign(D.X), 0.f, 0.f) : FVector(0.f, FMath::Sign(D.Y), 0.f);
		if (FVector::DotProduct(Owner->GetActorForwardVector(), -Normal) < 0.3f)
		{
			continue; // must face the block
		}
		PushObj = *It;
		FaceDir = -Normal;
		const float FaceDist = FMath::Abs(Normal.X) > 0.f ? E.X : E.Y;
		const FVector Stand = FVector(P.X, P.Y, P.Z) - Normal * FVector::DotProduct(D, Normal) + Normal * (FaceDist + R + 5.f);
		Owner->SetActorLocationAndRotation(FVector(Stand.X, Stand.Y, P.Z), FaceDir.Rotation());
		Enter(EPopTraversal::PushPull, ClipPushIdle, true);
		Owner->PlayPrinceSound(TEXT("push"));
		return true;
	}
	return false;
}

void FPopTraversal::ReleasePush()
{
	if (State == EPopTraversal::PushPull)
	{
		PushObj.Reset();
		Exit(false);
	}
}

void FPopTraversal::PushTick(float Dt, const FVector2D& Stick)
{
	APopGameplayObject* O = PushObj.Get();
	if (!O)
	{
		Exit(false);
		return;
	}
	Owner->GetCharacterMovement()->Velocity = FVector::ZeroVector;
	const float In = FMath::Abs(Stick.Y) > 0.35f ? FMath::Sign(Stick.Y) : 0.f; // forward = push, back = pull
	if (In == 0.f)
	{
		SetLoop(ClipPushIdle);
		return;
	}
	const FVector Delta = FaceDir * In * 90.f * Dt; // act_278: 1.25 m in 1.33 s
	if (In > 0.f)
	{
		if (O->TryMove(Delta, Owner)) Owner->SetActorLocation(Owner->GetActorLocation() + Delta);
	}
	else
	{
		// pull: the Prince steps back first (sweep: stop at walls), then the block follows
		FHitResult Hit;
		const FVector Before = Owner->GetActorLocation();
		Owner->SetActorLocation(Before + Delta, true, &Hit);
		const FVector Moved = Owner->GetActorLocation() - Before;
		if (!Moved.IsNearlyZero() && !O->TryMove(Moved, Owner)) Owner->SetActorLocation(Before);
	}
	SetLoop(In > 0.f ? ClipPush : ClipPull);
}
