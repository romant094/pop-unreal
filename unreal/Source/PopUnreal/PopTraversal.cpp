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
	default: return TEXT("None");
	}
}

void FPopTraversal::PlayClip(int32 Clip, bool bLoop)
{
	const FString Path = FString::Printf(TEXT("/Game/Pop/Characters/Prince/SkeletalMeshes/Princeact_%03d.Princeact_%03d"), Clip, Clip);
	UAnimSequence* Seq = LoadObject<UAnimSequence>(nullptr, *Path);
	if (!Seq)
	{
		// clips split in parts are named act_NNN_0, act_NNN_1 ...
		const FString P0 = FString::Printf(TEXT("/Game/Pop/Characters/Prince/SkeletalMeshes/Princeact_%03d_0.Princeact_%03d_0"), Clip, Clip);
		Seq = LoadObject<UAnimSequence>(nullptr, *P0);
	}
	if (Seq)
	{
		Owner->GetMesh()->PlayAnimation(Seq, bLoop);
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
	StartLoc = Owner->GetActorLocation();
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	M->SetMovementMode(MOVE_Flying);
	M->Velocity = FVector::ZeroVector;
	M->bOrientRotationToMovement = false;
	PlayClip(Clip, bLoop);
	UE_LOG(LogTemp, Display, TEXT("PopTraversal -> %s (act_%03d)"), StateName(), Clip);
}

void FPopTraversal::Exit(bool bFall)
{
	UE_LOG(LogTemp, Display, TEXT("PopTraversal %s -> None"), StateName());
	State = EPopTraversal::None;
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	M->bOrientRotationToMovement = true;
	M->SetMovementMode(bFall ? MOVE_Falling : MOVE_Walking);
	Owner->RestoreLocomotion();
	LedgeCooldown = 0.35f;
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
	if (State == EPopTraversal::LedgeHang)
	{
		Exit(true);
		return true;
	}
	return false;
}

void FPopTraversal::Tick(float Dt, const FVector2D& Stick, const FVector& StickWorld)
{
	UCharacterMovementComponent* M = Owner->GetCharacterMovement();
	LedgeCooldown = FMath::Max(0.f, LedgeCooldown - Dt);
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
