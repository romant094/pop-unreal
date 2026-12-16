#include "PopCharacter.h"

#include "Animation/AnimSingleNodeInstance.h"
#include "Animation/BlendSpace.h"
#include "Camera/CameraComponent.h"
#include "Camera/PlayerCameraManager.h"
#include "Components/CapsuleComponent.h"
#include "EnhancedInputComponent.h"
#include "EnhancedInputSubsystems.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "GameFramework/SpringArmComponent.h"
#include "InputAction.h"
#include "InputActionValue.h"
#include "InputMappingContext.h"
#include "Misc/CommandLine.h"
#include "Misc/Paths.h"
#include "PopControlSettings.h"
#include "PopControlsMenu.h"
#include "PopMoveMath.h"
#include "Engine/DamageEvents.h"
#include "Engine/OverlapResult.h"
#include "Kismet/GameplayStatics.h"
#include "PopAnim.h"
#include "Misc/FileHelper.h"
#include "PhysicalMaterials/PhysicalMaterial.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonReader.h"
#include "Dom/JsonObject.h"
#include "PopEnemy.h"
#include "PopGameplayObject.h"
#include "PopGameInstance.h"
#include "PopHud.h"
#include "PopSave.h"
#include "PopRewind.h"
#include "PopTraversal.h"
#include "UserSettings/EnhancedInputUserSettings.h"
#include "UnrealClient.h"
#include "Containers/Ticker.h"

APopCharacter::APopCharacter()
{
	PrimaryActorTick.bCanEverTick = true;
	GetCapsuleComponent()->InitCapsuleSize(35.f, 90.f);

	// Character faces its movement direction; the camera orbits freely (modern third-person standard).
	bUseControllerRotationPitch = false;
	bUseControllerRotationYaw = false;
	bUseControllerRotationRoll = false;

	UCharacterMovementComponent* Move = GetCharacterMovement();
	Move->bOrientRotationToMovement = true;
	Move->RotationRate = FRotator(0.f, 720.f, 0.f);
	Move->MaxWalkSpeed = RunSpeed;
	Move->MinAnalogWalkSpeed = MinAnalogSpeed;
	Move->MaxAcceleration = 2400.f;              // reach run speed in ~0.2 s
	Move->BrakingDecelerationWalking = 2600.f;   // stop quickly: precise steps on ledges
	Move->GroundFriction = 8.f;
	Move->JumpZVelocity = 520.f;
	Move->AirControl = 0.35f;
	Move->bCanWalkOffLedges = true;

	CameraBoom = CreateDefaultSubobject<USpringArmComponent>(TEXT("CameraBoom"));
	CameraBoom->SetupAttachment(RootComponent);
	CameraBoom->TargetArmLength = 380.f;
	CameraBoom->SocketOffset = FVector(0.f, 0.f, 60.f);
	CameraBoom->bUsePawnControlRotation = true;
	CameraBoom->bEnableCameraLag = true;
	CameraBoom->CameraLagSpeed = 12.f;

	FollowCamera = CreateDefaultSubobject<UCameraComponent>(TEXT("FollowCamera"));
	FollowCamera->SetupAttachment(CameraBoom, USpringArmComponent::SocketName);
	FollowCamera->bUsePawnControlRotation = false;
	FollowCamera->FieldOfView = 75.f;

	Rewind = CreateDefaultSubobject<UPopRewindComponent>(TEXT("Rewind"));
}

void APopCharacter::LoadDefaultInputAssets()
{
	auto Load = [](auto& Ptr, const TCHAR* Path)
	{
		if (!Ptr)
		{
			Ptr = LoadObject<std::remove_reference_t<decltype(*Ptr)>>(nullptr, Path);
		}
	};
	Load(GameplayContext, TEXT("/Game/Pop/Input/IMC_Gameplay.IMC_Gameplay"));
	Load(MoveAction, TEXT("/Game/Pop/Input/IA_Move.IA_Move"));
	Load(LookMouseAction, TEXT("/Game/Pop/Input/IA_LookMouse.IA_LookMouse"));
	Load(LookStickAction, TEXT("/Game/Pop/Input/IA_LookStick.IA_LookStick"));
	Load(JumpAction, TEXT("/Game/Pop/Input/IA_Jump.IA_Jump"));
	Load(WalkAction, TEXT("/Game/Pop/Input/IA_Walk.IA_Walk"));
	Load(PauseAction, TEXT("/Game/Pop/Input/IA_Pause.IA_Pause"));
	Load(RollAction, TEXT("/Game/Pop/Input/IA_Roll.IA_Roll"));
	Load(RewindAction, TEXT("/Game/Pop/Input/IA_Rewind.IA_Rewind"));
	Load(SlowMotionAction, TEXT("/Game/Pop/Input/IA_SlowMotion.IA_SlowMotion"));
	Load(AttackAction, TEXT("/Game/Pop/Input/IA_Attack.IA_Attack"));
	Load(BlockAction, TEXT("/Game/Pop/Input/IA_Block.IA_Block"));
	Load(DaggerAction, TEXT("/Game/Pop/Input/IA_Vault.IA_Vault")); // Triangle: vault / dagger power
}

void APopCharacter::BeginPlay()
{
	Super::BeginPlay();
	GetCharacterMovement()->MaxWalkSpeed = RunSpeed;
	GetCharacterMovement()->MinAnalogWalkSpeed = MinAnalogSpeed;
	SetupVisuals();
	Traversal = MakeShared<FPopTraversal>(this);
	LoadSurfaces();
	Health = MaxHealth;
	bool bArrived = false;
	if (PopSave::Continue(this))
	{
		return; // opening the saved map
	}
	if (UPopGameInstance* GI = Cast<UPopGameInstance>(GetGameInstance()); GI && GI->bHasPendingTransform)
	{
		// arrived through a portal: continue at the same world position
		GI->bHasPendingTransform = false;
		bArrived = true;
		SetActorTransform(GI->PendingTransform, false, nullptr, ETeleportType::TeleportPhysics);
		if (Controller) Controller->SetControlRotation(GI->PendingControlRotation);
		if (GI->Health > 0.f) Health = GI->Health;
		if (UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>(); RS && GI->SandTanks >= 0) RS->SandTanks = GI->SandTanks;
	}
	if (APlayerController* HudPC = Cast<APlayerController>(Controller))
	{
		Hud = CreateWidget<UPopHud>(HudPC, UPopHud::StaticClass());
		if (Hud)
		{
			Hud->AddToViewport(1);
		}
	}
	BaseYawRate = StickYawRate;
	BasePitchRate = StickPitchRate;
	ApplyControlSettings();
	bParkourTest = FParse::Value(FCommandLine::Get(), TEXT("PopParkourTest="), ParkourScenario) || FParse::Param(FCommandLine::Get(), TEXT("PopParkourTest"));
	if (bParkourTest)
	{
		if (ParkourScenario == TEXT("side")) SetActorLocation(FVector(0.f, 1420.f, 92.f));
		if (ParkourScenario == TEXT("hang")) SetActorLocation(FVector(0.f, -1000.f, 92.f));
		if (ParkourScenario == TEXT("objects")) SetActorLocation(FVector(100.f, -400.f, 92.f));
		if (ParkourScenario == TEXT("pole")) SetActorLocation(FVector(-700.f, 700.f, 92.f));
		if (ParkourScenario == TEXT("ladder")) SetActorLocation(FVector(0.f, 2500.f, 92.f));
		if (ParkourScenario == TEXT("column")) { SetActorLocation(FVector(-600.f, 3200.f, 92.f)); JumpAtX = -260.f; }
		if (ParkourScenario == TEXT("rope")) { SetActorLocation(FVector(-600.f, 3900.f, 92.f)); JumpAtX = -250.f; }
		if (ParkourScenario == TEXT("beam")) SetActorLocation(FVector(30.f, 4600.f, 300.f));
		if (ParkourScenario == TEXT("fountain")) { SetActorLocationAndRotation(FVector(-600.f, -250.f, 92.f), FRotator(0.f, 90.f, 0.f)); Health = 40.f; }
		if (ParkourScenario == TEXT("push")) SetActorLocationAndRotation(FVector(300.f, -1240.f, 92.f), FRotator(0.f, 90.f, 0.f));
		FString Tp;
		if (!bArrived && FParse::Value(FCommandLine::Get(), TEXT("PopTeleport="), Tp, false))
		{
			TArray<FString> P;
			Tp.ParseIntoArray(P, TEXT(","));
			if (P.Num() >= 4)
			{
				const FRotator R(0.f, FCString::Atof(*P[3]), 0.f);
				SetActorLocationAndRotation(FVector(FCString::Atof(*P[0]), FCString::Atof(*P[1]), FCString::Atof(*P[2])), R, false, nullptr, ETeleportType::TeleportPhysics);
				if (Controller) Controller->SetControlRotation(FRotator(-15.f, R.Yaw, 0.f));
			}
		}
		if (ParkourScenario == TEXT("combat") || ParkourScenario == TEXT("freeze"))
		{
			FActorSpawnParameters P;
			P.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
			GetWorld()->SpawnActor<APopEnemy>(APopEnemy::StaticClass(), GetActorLocation() + GetActorForwardVector() * 500.f, FRotator(0.f, 180.f, 0.f), P);
		}
	}
	bAutoTest = bParkourTest || FParse::Param(FCommandLine::Get(), TEXT("PopAutoTest"));
	if (FParse::Param(FCommandLine::Get(), TEXT("PopMenuTest")))
	{
		// open the Controls menu, switch layout presets, log bindings, screenshot, quit (core ticker runs while paused)
		TWeakObjectPtr<APopCharacter> Self(this);
		TSharedRef<float> T = MakeShared<float>(0.f);
		TSharedRef<int32> Step = MakeShared<int32>(0);
		FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([Self, T, Step](float Dt)
		{
			APopCharacter* C = Self.Get();
			APlayerController* PC = C ? Cast<APlayerController>(C->Controller) : nullptr;
			if (!PC) return true;
			*T += Dt;
			ULocalPlayer* LP = PC->GetLocalPlayer();
			auto LogKeys = [LP](const TCHAR* When)
			{
				UE_LOG(LogTemp, Display, TEXT("PopMenuTest %s: Move_Pad=%s LookStick_Pad=%s Jump_Pad=%s Rewind_Pad=%s Jump_KBM=%s"), When,
					*PopInputRemap::CurrentKey(LP, "Move_Pad").ToString(), *PopInputRemap::CurrentKey(LP, "LookStick_Pad").ToString(),
					*PopInputRemap::CurrentKey(LP, "Jump_Pad").ToString(), *PopInputRemap::CurrentKey(LP, "Rewind_Pad").ToString(),
					*PopInputRemap::CurrentKey(LP, "Jump_KBM").ToString());
			};
			FString Dir;
			if (!FParse::Value(FCommandLine::Get(), TEXT("PopShotDir="), Dir)) Dir = FPaths::ScreenShotDir();
			if (*Step == 0 && *T > 3.f) { LogKeys(TEXT("start")); UPopControlsMenu::Toggle(PC); ++*Step; }
			else if (*Step == 1 && *T > 5.f) { FScreenshotRequest::RequestScreenshot(FPaths::Combine(Dir, TEXT("menu_0.png")), true, false); ++*Step; }
			else if (*Step == 2 && *T > 6.f) { PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::LeftHanded); LogKeys(TEXT("left-handed")); ++*Step; }
			else if (*Step == 3 && *T > 7.f) { PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::ClassicPoP); LogKeys(TEXT("classic")); ++*Step; }
			else if (*Step == 4 && *T > 8.f) { PopInputRemap::Rebind(LP, "Jump_KBM", EKeys::J); LogKeys(TEXT("jump->J")); ++*Step; }
			else if (*Step == 5 && *T > 9.f) { PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::Default); LogKeys(TEXT("default")); ++*Step; }
			else if (*Step == 6 && *T > 10.f) { UE_LOG(LogTemp, Display, TEXT("PopAutoTest done")); FGenericPlatformMisc::RequestExit(false); return false; }
			return true;
		}));
	}
	if (APlayerController* PC = Cast<APlayerController>(Controller))
	{
		// start behind the character, slightly from above; keep the camera out of straight up/down views
		PC->SetControlRotation(FRotator(-15.f, GetActorRotation().Yaw, 0.f));
		if (PC->PlayerCameraManager)
		{
			PC->PlayerCameraManager->ViewPitchMin = -70.f;
			PC->PlayerCameraManager->ViewPitchMax = 40.f;
		}
	}
}

void APopCharacter::AutoTestTick(float DeltaSeconds)
{
	AutoTime += DeltaSeconds;
	// phases: settle, slow stick (walk), half stick (jog), full stick (run), turn, jump
	struct FPhase { float End; FVector2D Stick; const TCHAR* Name; };
	// parkour scenarios for /Game/Maps/Gym (tools/ue_gym.py); "runjump" presses Jump as soon as a wall move can start
	static const FPhase WallUp[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {5.f, {0.f, 1.f}, TEXT("runjump")}, {9.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase Climb[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {5.f, {0.f, -1.f}, TEXT("runjump")}, {5.5f, {0.f, 0.f}, TEXT("hold")},
		{7.f, {1.f, 0.f}, TEXT("shimmy")}, {7.5f, {0.f, 0.f}, TEXT("hold")}, {7.6f, {0.f, 0.5f}, TEXT("jump")}, {10.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase Side[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {5.f, {0.f, 1.f}, TEXT("runjump")}, {8.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase Hang[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {5.f, {-1.f, 0.f}, TEXT("runjump")}, {6.f, {0.f, 0.f}, TEXT("hold")},
		{9.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase RewindTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {4.f, {0.6f, 0.8f}, TEXT("run")},
		{5.5f, {0.f, 0.f}, TEXT("rewind")}, {6.f, {0.f, 0.f}, TEXT("release")}, {7.f, {0.f, 0.f}, TEXT("rewind2")},
		{7.5f, {0.f, 0.f}, TEXT("release")}, {8.f, {0.f, 0.f}, TEXT("rewind3")}, {9.f, {0.f, 0.f}, TEXT("release")}};
	static const FPhase CombatTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {3.5f, {0.f, 0.f}, TEXT("block")}, {4.5f, {0.f, 0.f}, TEXT("unblock")},
		{4.6f, {0.f, 0.f}, TEXT("attack")}, {4.8f, {0.f, 0.f}, TEXT("attack")}, {5.0f, {0.f, 0.f}, TEXT("attack")}, {6.5f, {0.f, 0.f}, TEXT("wait")},
		{6.6f, {0.f, 0.f}, TEXT("attack")}, {6.8f, {0.f, 0.f}, TEXT("attack")}, {7.0f, {0.f, 0.f}, TEXT("attack")}, {8.5f, {0.f, 0.f}, TEXT("wait")},
		{8.6f, {0.f, 0.f}, TEXT("dagger")}, {10.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase ObjectsTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {2.5f, {0.f, 0.6f}, TEXT("walk")}, {2.6f, {0.f, 0.f}, TEXT("attack")},
		{3.6f, {0.f, 0.f}, TEXT("wait")}, {5.5f, {0.f, 0.6f}, TEXT("walk")}, {7.f, {0.f, 0.f}, TEXT("wait")}, {9.f, {0.f, 0.6f}, TEXT("walk")},
		{9.5f, {-1.f, 0.f}, TEXT("walk")}, {11.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase ProbeTest[] = {{1.5f, {0.f, 0.f}, TEXT("idle")}, {4.f, {0.f, 1.f}, TEXT("runjump")}, {5.5f, {0.f, 0.5f}, TEXT("hold")},
		{5.6f, {0.f, 0.5f}, TEXT("jump")}, {7.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase PoleTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {4.f, {0.f, 1.f}, TEXT("jumpatpole")},
		{5.5f, {0.f, 0.f}, TEXT("hold")}, {5.6f, {0.f, 1.f}, TEXT("jump")}, {8.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase LadderTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {9.f, {0.f, 1.f}, TEXT("climb")}, {11.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase ColumnTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {4.f, {0.f, 1.f}, TEXT("jumpatpole")}, {5.f, {0.f, 1.f}, TEXT("up")},
		{5.5f, {0.f, -1.f}, TEXT("slide")}, {6.5f, {1.f, 0.f}, TEXT("orbit")}, {6.6f, {0.f, 0.f}, TEXT("jump")}, {8.5f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase RopeTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {4.f, {0.f, 1.f}, TEXT("jumpatpole")}, {5.5f, {0.f, 0.f}, TEXT("swing")},
		{6.5f, {0.f, 1.f}, TEXT("up")}, {6.9f, {0.f, 0.f}, TEXT("jump")}, {8.5f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase PushTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {2.2f, {0.f, 0.f}, TEXT("block")}, {4.5f, {0.f, 1.f}, TEXT("push")},
		{6.f, {0.f, -1.f}, TEXT("pull")}, {6.2f, {0.f, 0.f}, TEXT("unblock")}, {7.5f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase FountainTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {2.2f, {0.f, 0.f}, TEXT("dagger")}, {3.2f, {0.f, 0.7f}, TEXT("walk")},
		{3.8f, {0.f, 0.f}, TEXT("dagger")}, {5.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase SlowTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {2.5f, {0.f, 0.f}, TEXT("slowmo")}, {8.f, {0.f, 0.6f}, TEXT("walk")},
		{14.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase FreezeTest[] = {{2.f, {0.f, 0.f}, TEXT("idle")}, {2.5f, {0.f, 0.f}, TEXT("dagger")}, {4.f, {0.f, 0.f}, TEXT("wait")},
		{4.5f, {0.f, 0.f}, TEXT("attack")}, {6.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase BeamTest[] = {{1.5f, {0.f, 0.f}, TEXT("idle")}, {6.f, {0.f, 1.f}, TEXT("walk")}, {7.f, {0.f, 0.f}, TEXT("settle")}};
	static const FPhase Phases[] = {
		{4.f, {0.f, 0.f}, TEXT("idle")}, {8.f, {0.f, 0.3f}, TEXT("stick 0.30")}, {11.f, {0.f, 0.6f}, TEXT("stick 0.60")},
		{14.f, {0.f, 1.f}, TEXT("stick 1.00")}, {16.f, {1.f, 0.f}, TEXT("stick right")}, {18.f, {0.f, 0.f}, TEXT("jump")}};
	const FPhase* Cur = nullptr;
	TArrayView<const FPhase> List(Phases);
	if (bParkourTest)
	{
		List = ParkourScenario == TEXT("climb") ? TArrayView<const FPhase>(Climb) : ParkourScenario == TEXT("side") ? TArrayView<const FPhase>(Side)
			: ParkourScenario == TEXT("hang") ? TArrayView<const FPhase>(Hang) : ParkourScenario == TEXT("rewind") ? TArrayView<const FPhase>(RewindTest)
			: ParkourScenario == TEXT("combat") ? TArrayView<const FPhase>(CombatTest)
			: ParkourScenario == TEXT("objects") ? TArrayView<const FPhase>(ObjectsTest)
			: ParkourScenario == TEXT("probe") ? TArrayView<const FPhase>(ProbeTest)
			: ParkourScenario == TEXT("pole") ? TArrayView<const FPhase>(PoleTest)
			: ParkourScenario == TEXT("ladder") ? TArrayView<const FPhase>(LadderTest)
			: ParkourScenario == TEXT("column") ? TArrayView<const FPhase>(ColumnTest)
			: ParkourScenario == TEXT("rope") ? TArrayView<const FPhase>(RopeTest)
			: ParkourScenario == TEXT("beam") ? TArrayView<const FPhase>(BeamTest)
			: ParkourScenario == TEXT("push") ? TArrayView<const FPhase>(PushTest)
			: ParkourScenario == TEXT("slowmo") ? TArrayView<const FPhase>(SlowTest)
			: ParkourScenario == TEXT("freeze") ? TArrayView<const FPhase>(FreezeTest)
			: ParkourScenario == TEXT("fountain") ? TArrayView<const FPhase>(FountainTest)
			: TArrayView<const FPhase>(WallUp);
	}
	static int32 LastPhase = -1;
	for (int32 I = 0; I < List.Num(); ++I)
	{
		if (AutoTime < List[I].End)
		{
			Cur = &List[I];
			if (bParkourTest && I != LastPhase && FCString::Strcmp(Cur->Name, TEXT("jump")) == 0)
			{
				LastStick = Cur->Stick;
				JumpPressed();
			}
			if (bParkourTest && I != LastPhase && FString(Cur->Name).StartsWith(TEXT("rewind")))
			{
				RewindStarted();
			}
			if (bParkourTest && I != LastPhase && FCString::Strcmp(Cur->Name, TEXT("release")) == 0)
			{
				RewindCompleted();
			}
			if (bParkourTest && I != LastPhase)
			{
				const FString N = Cur->Name;
				if (N == TEXT("attack")) AttackPressed();
				else if (N == TEXT("dagger")) DaggerPressed();
				else if (N == TEXT("block")) BlockStarted();
				else if (N == TEXT("unblock")) BlockCompleted();
				else if (N == TEXT("slowmo")) SlowMotionPressed();
			}
			if (bParkourTest && I != LastPhase && FCString::Strcmp(Cur->Name, TEXT("drop")) == 0)
			{
				RollPressed();
			}
			if (bParkourTest && FCString::Strcmp(Cur->Name, TEXT("jumpatpole")) == 0 && !bRunJumpDone && GetActorLocation().X >= JumpAtX)
			{
				bRunJumpDone = true;
				JumpPressed();
			}
			if (bParkourTest && FCString::Strcmp(Cur->Name, TEXT("runjump")) == 0 && Traversal && !Traversal->IsActive() && !bRunJumpDone)
			{
				bRunJumpDone = Traversal->OnJump(Cur->Stick);
			}
			LastPhase = I;
			break;
		}
	}
	if (!Cur)
	{
		UE_LOG(LogTemp, Display, TEXT("PopAutoTest done"));
		FGenericPlatformMisc::RequestExit(false);
		return;
	}
	if (!Cur->Stick.IsZero())
	{
		ApplyMoveInput(Cur->Stick);
	}
	if (!bParkourTest && FCString::Strcmp(Cur->Name, TEXT("jump")) == 0 && AutoTime > 16.2f && AutoTime < 16.3f)
	{
		JumpPressed();
	}
	if (AutoTime >= AutoNextLog)
	{
		AutoNextLog += bParkourTest ? 0.25f : 0.5f;
		UE_LOG(LogTemp, Display, TEXT("PopAutoTest t=%.1f %s speed=%.0f cm/s pos=%s floor=%d state=%s health=%.0f"), AutoTime, Cur->Name,
			GetVelocity().Size2D(), *GetActorLocation().ToCompactString(), GetCharacterMovement()->IsMovingOnGround() ? 1 : 0,
			Traversal ? (bBeamMode ? TEXT("Beam") : Traversal->StateName()) : TEXT("-"), Health);
	}
	static const float NormalShots[] = {3.5f, 7.5f, 10.5f, 13.5f, 16.5f};
	static const float ParkourShots[] = {3.f, 4.f, 5.5f, 6.5f, 8.5f};
	const float* ShotTimes = bParkourTest ? ParkourShots : NormalShots;
	if (AutoShot < 5 && AutoTime >= ShotTimes[AutoShot])
	{
		FString Dir;
		if (!FParse::Value(FCommandLine::Get(), TEXT("PopShotDir="), Dir))
		{
			Dir = FPaths::ScreenShotDir();
		}
		FScreenshotRequest::RequestScreenshot(FPaths::Combine(Dir, FString::Printf(TEXT("autotest_%d.png"), AutoShot)), false, false);
		++AutoShot;
	}
}

void APopCharacter::SetupVisuals()
{
	USkeletalMeshComponent* M = GetMesh();
	if (!M->GetSkeletalMeshAsset())
	{
		if (USkeletalMesh* SK = LoadObject<USkeletalMesh>(nullptr, TEXT("/Game/Pop/Characters/Prince/SK_Prince.SK_Prince")))
		{
			M->SetSkeletalMeshAsset(SK);
			M->SetRelativeLocationAndRotation(FVector(0.f, 0.f, -GetCapsuleComponent()->GetScaledCapsuleHalfHeight()),
				FRotator(0.f, MeshYawOffset, 0.f));
		}
	}
	if (!LocomotionBlendSpace)
	{
		LocomotionBlendSpace = LoadObject<UBlendSpace>(nullptr, TEXT("/Game/Pop/Characters/Prince/BS_Locomotion.BS_Locomotion"));
	}
	if (LocomotionBlendSpace && M->GetSkeletalMeshAsset())
	{
		// No animation blueprint yet: the blend space plays in a single-node instance driven by speed (Tick).
		M->PlayAnimation(LocomotionBlendSpace, true);
	}
}

void APopCharacter::NotifyControllerChanged()
{
	Super::NotifyControllerChanged();
	LoadDefaultInputAssets();
	if (const APlayerController* PC = Cast<APlayerController>(Controller))
	{
		if (UEnhancedInputLocalPlayerSubsystem* Sub = ULocalPlayer::GetSubsystem<UEnhancedInputLocalPlayerSubsystem>(PC->GetLocalPlayer()))
		{
			if (GameplayContext)
			{
				// player remapping: the context's mappable keys go into the user's key profile (saved per user)
				if (UEnhancedInputUserSettings* US = Sub->GetUserSettings())
				{
					US->RegisterInputMappingContext(GameplayContext);
				}
				Sub->AddMappingContext(GameplayContext, 0);
			}
		}
	}
}

void APopCharacter::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	LoadDefaultInputAssets();
	UEnhancedInputComponent* EIC = Cast<UEnhancedInputComponent>(PlayerInputComponent);
	if (!EIC)
	{
		UE_LOG(LogTemp, Error, TEXT("APopCharacter needs the Enhanced Input component (DefaultInput.ini)"));
		return;
	}
	if (MoveAction)
	{
		EIC->BindAction(MoveAction, ETriggerEvent::Triggered, this, &APopCharacter::Move);
		EIC->BindAction(MoveAction, ETriggerEvent::Completed, this, &APopCharacter::MoveCompleted);
	}
	if (LookMouseAction) EIC->BindAction(LookMouseAction, ETriggerEvent::Triggered, this, &APopCharacter::LookMouse);
	if (LookStickAction)
	{
		EIC->BindAction(LookStickAction, ETriggerEvent::Triggered, this, &APopCharacter::LookStick);
		EIC->BindAction(LookStickAction, ETriggerEvent::Completed, this, &APopCharacter::LookStickCompleted);
	}
	if (JumpAction)
	{
		EIC->BindAction(JumpAction, ETriggerEvent::Started, this, &APopCharacter::JumpPressed);
		EIC->BindAction(JumpAction, ETriggerEvent::Completed, this, &APopCharacter::JumpReleased);
	}
	if (RewindAction)
	{
		EIC->BindAction(RewindAction, ETriggerEvent::Started, this, &APopCharacter::RewindStarted);
		EIC->BindAction(RewindAction, ETriggerEvent::Completed, this, &APopCharacter::RewindCompleted);
	}
	if (SlowMotionAction) EIC->BindAction(SlowMotionAction, ETriggerEvent::Started, this, &APopCharacter::SlowMotionPressed);
	if (AttackAction) EIC->BindAction(AttackAction, ETriggerEvent::Started, this, &APopCharacter::AttackPressed);
	if (DaggerAction) EIC->BindAction(DaggerAction, ETriggerEvent::Started, this, &APopCharacter::DaggerPressed);
	if (BlockAction)
	{
		EIC->BindAction(BlockAction, ETriggerEvent::Started, this, &APopCharacter::BlockStarted);
		EIC->BindAction(BlockAction, ETriggerEvent::Completed, this, &APopCharacter::BlockCompleted);
	}
	if (RollAction) EIC->BindAction(RollAction, ETriggerEvent::Started, this, &APopCharacter::RollPressed);
	if (PauseAction) EIC->BindAction(PauseAction, ETriggerEvent::Started, this, &APopCharacter::PausePressed);
	if (WalkAction)
	{
		EIC->BindAction(WalkAction, ETriggerEvent::Started, this, &APopCharacter::WalkStarted);
		EIC->BindAction(WalkAction, ETriggerEvent::Completed, this, &APopCharacter::WalkCompleted);
	}
}

void APopCharacter::Move(const FInputActionValue& Value)
{
	if (!Controller)
	{
		return;
	}
	// Never normalize: magnitude = processed stick deflection -> speed (CharacterMovement scales max speed by it).
	ApplyMoveInput(Value.Get<FVector2D>());
}

void APopCharacter::ApplyMoveInput(FVector2D In)
{
	if (!Controller)
	{
		return;
	}
	if (In.SizeSquared() > 1.f)
	{
		In.Normalize(); // keyboard diagonals
	}
	const FVector2D Stick = PopMoveMath::RadialDeadZone(In, MoveDeadZoneInner, MoveDeadZoneOuter);
	const float Mag = Stick.Size();
	if (Mag <= 0.f)
	{
		return;
	}
	float Scale = PopMoveMath::SpeedFraction(Mag, MoveResponseExponent, MovePlateau);
	if (bWalkHeld)
	{
		Scale = FMath::Min(Scale, WalkFraction);
	}
	const FRotator Yaw(0.f, Controller->GetControlRotation().Yaw, 0.f);
	const FVector Forward = FRotationMatrix(Yaw).GetUnitAxis(EAxis::X);
	const FVector Right = FRotationMatrix(Yaw).GetUnitAxis(EAxis::Y);
	const FVector Dir = (Forward * Stick.Y + Right * Stick.X).GetSafeNormal();
	LastStick = Stick;
	LastStickWorld = Dir * Mag;
	if (Traversal && Traversal->IsActive())
	{
		return; // the traversal state reads LastStick / LastStickWorld
	}
	if (const UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>(); RS && RS->IsRewinding())
	{
		return;
	}
	if (bDead || AttackTime >= 0.f)
	{
		return;
	}
	if (bBlocking)
	{
		Scale = FMath::Min(Scale, WalkFraction); // shuffle slowly while blocking
	}
	AddMovementInput(Dir, Scale);
}

void APopCharacter::MoveCompleted(const FInputActionValue& Value)
{
}

void APopCharacter::LookMouse(const FInputActionValue& Value)
{
	if (bAutoTest)
	{
		return; // the OS cursor would move the camera during scripted tests
	}
	const FVector2D V = Value.Get<FVector2D>() * MouseSensitivity;
	AddControllerYawInput(bInvertX ? -V.X : V.X);
	AddControllerPitchInput(bInvertY ? V.Y : -V.Y);
}

void APopCharacter::LookStick(const FInputActionValue& Value)
{
	StickLook = Value.Get<FVector2D>();
}

void APopCharacter::LookStickCompleted(const FInputActionValue& Value)
{
	StickLook = FVector2D::ZeroVector;
}

void APopCharacter::WalkStarted(const FInputActionValue& Value)
{
	bWalkHeld = bToggleHolds ? !bWalkHeld : true;
}

void APopCharacter::WalkCompleted(const FInputActionValue& Value)
{
	if (!bToggleHolds)
	{
		bWalkHeld = false;
	}
}

void APopCharacter::JumpPressed()
{
	if (Traversal && Traversal->OnJump(LastStick))
	{
		return;
	}
	Jump();
}

void APopCharacter::JumpReleased()
{
	StopJumping();
}

void APopCharacter::RollPressed()
{
	if (Traversal)
	{
		Traversal->OnDrop();
	}
}

namespace
{
	// Prince combat clips (AI combat function 057ccb6e): combo 547 -> 557 -> 565, block 434, death 62
	constexpr int32 ComboClips[] = {547, 557, 565};
	constexpr int32 ClipBlock = 434, ClipDeath = 62;
}

void APopCharacter::AttackPressed()
{
	if (bDead || (Traversal && Traversal->IsActive()) || bBlocking || !GetCharacterMovement()->IsMovingOnGround())
	{
		return;
	}
	if (AttackTime >= 0.f)
	{
		bComboQueued = Combo < 2; // chain within the current swing
		return;
	}
	Combo = 0;
	AttackTime = 0.f;
	if (FMath::FRand() < 0.35f) PlayPrinceSound(TEXT("attack_voice"));
	bAttackHit = false;
	AttackLength = FMath::Max(PopAnim::Play(GetMesh(), TEXT("Prince"), ComboClips[0], false, 1.2f), 0.35f);
}

void APopCharacter::BlockStarted()
{
	if (Traversal && Traversal->GetState() == EPopTraversal::PushPull)
	{
		Traversal->ReleasePush(); // toggle mode: second press lets go
		return;
	}
	if (bDead || AttackTime >= 0.f || (Traversal && Traversal->IsActive()))
	{
		return;
	}
	if (Traversal && !bBlocking && Traversal->TryGrabPush())
	{
		return; // Block next to a push block grabs it (Prince_ActKitPushPull)
	}
	bBlocking = bToggleHolds ? !bBlocking : true;
	if (bBlocking)
	{
		PopAnim::Play(GetMesh(), TEXT("Prince"), ClipBlock, true);
	}
	else
	{
		RestoreLocomotion();
	}
}

void APopCharacter::BlockCompleted()
{
	if (!bToggleHolds && Traversal && Traversal->GetState() == EPopTraversal::PushPull)
	{
		Traversal->ReleasePush();
		return;
	}
	if (!bToggleHolds && bBlocking)
	{
		bBlocking = false;
		RestoreLocomotion();
	}
}

void APopCharacter::DaggerPressed()
{
	{
		TArray<FOverlapResult> Near;
		FCollisionQueryParams Q0(SCENE_QUERY_STAT(PopInteract), false, this);
		GetWorld()->OverlapMultiByChannel(Near, GetActorLocation(), FQuat::Identity, ECC_WorldDynamic, FCollisionShape::MakeSphere(180.f), Q0);
		for (const FOverlapResult& H : Near)
		{
			if (APopGameplayObject* O = Cast<APopGameplayObject>(H.GetActor()); O && O->Interact(this))
			{
				return;
			}
		}
	}
	// finisher: stab a downed sand creature within reach and absorb its sand
	TArray<FOverlapResult> Hits;
	FCollisionQueryParams Q(SCENE_QUERY_STAT(PopDagger), false, this);
	GetWorld()->OverlapMultiByChannel(Hits, GetActorLocation(), FQuat::Identity, ECC_Pawn, FCollisionShape::MakeSphere(220.f), Q);
	for (const FOverlapResult& H : Hits)
	{
		if (APopEnemy* E = Cast<APopEnemy>(H.GetActor()); E && E->IsDowned())
		{
			SetActorRotation((E->GetActorLocation() - GetActorLocation()).GetSafeNormal2D().Rotation());
			if (E->Absorb())
			{
				if (UPopRewindSubsystem* S = GetWorld()->GetSubsystem<UPopRewindSubsystem>())
				{
					S->SandTanks = FMath::Min(S->SandTanks + 1, S->MaxSandTanks);
				}
				PopAnim::Play(GetMesh(), TEXT("Prince"), ComboClips[2], false, 1.5f);
				AttackTime = 0.f;
				AttackLength = 0.5f;
				bAttackHit = true;
				return;
			}
		}
	}
	// freeze attack (Prince_Bhv_FreezeAttack): a standing creature within reach in front, one sand tank; action 458,
	// the sand wave (SandWave, grows for 0.7 s) leaves 0.35 s later and freezes the creatures around
	UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>();
	if (!RS || RS->SandTanks <= 0 || AttackTime >= 0.f || !GetCharacterMovement()->IsMovingOnGround())
	{
		return;
	}
	for (const FOverlapResult& H : Hits)
	{
		APopEnemy* E = Cast<APopEnemy>(H.GetActor());
		if (!E || E->IsDowned() || E->GetState() == EPopEnemyState::Dead || E->GetState() == EPopEnemyState::Frozen ||
			FVector::DotProduct(GetActorForwardVector(), (E->GetActorLocation() - GetActorLocation()).GetSafeNormal2D()) < 0.3f)
		{
			continue;
		}
		RS->SandTanks--;
		SetActorRotation((E->GetActorLocation() - GetActorLocation()).GetSafeNormal2D().Rotation());
		AttackLength = PopAnim::Play(GetMesh(), TEXT("Prince"), 458);
		AttackTime = 0.f;
		bAttackHit = true; // no sword hit during the freeze move
		UE_LOG(LogTemp, Display, TEXT("PopCombat freeze attack (sand tanks %d)"), RS->SandTanks);
		FTimerHandle T;
		GetWorldTimerManager().SetTimer(T, FTimerDelegate::CreateWeakLambda(this, [this]()
		{
			TArray<FOverlapResult> Near;
			FCollisionQueryParams Q2(SCENE_QUERY_STAT(PopFreeze), false, this);
			GetWorld()->OverlapMultiByChannel(Near, GetActorLocation(), FQuat::Identity, ECC_Pawn, FCollisionShape::MakeSphere(500.f), Q2);
			for (const FOverlapResult& N : Near)
			{
				if (APopEnemy* F = Cast<APopEnemy>(N.GetActor())) F->Freeze(8.f);
			}
		}), 0.35f, false);
		return;
	}
}

void APopCharacter::CombatTick(float Dt)
{
	if (AttackTime < 0.f)
	{
		return;
	}
	AttackTime += Dt;
	if (!bAttackHit && AttackTime > AttackLength * 0.35f)
	{
		bAttackHit = true;
		// lunge a little and hit everything in a cone in front
		LaunchCharacter(GetActorForwardVector() * 300.f, true, false);
		TArray<FOverlapResult> Hits;
		FCollisionQueryParams Q(SCENE_QUERY_STAT(PopSword), false, this);
		const FVector C = GetActorLocation() + GetActorForwardVector() * 110.f;
		GetWorld()->OverlapMultiByChannel(Hits, C, FQuat::Identity, ECC_Pawn, FCollisionShape::MakeSphere(100.f), Q);
		TSet<AActor*> Done;
		for (const FOverlapResult& H : Hits)
		{
			AActor* A = H.GetActor();
			if (A && A != this && !Done.Contains(A) && (Cast<APopEnemy>(A) || Cast<APopGameplayObject>(A)))
			{
				Done.Add(A);
				UGameplayStatics::ApplyDamage(A, AttackDamage * (Combo == 2 ? 1.6f : 1.f), GetController(), this, UDamageType::StaticClass());
				if (Cast<APopEnemy>(A)) PlayPrinceSound(TEXT("hit"));
			}
		}
	}
	if (AttackTime >= AttackLength)
	{
		if (bComboQueued && Combo < 2)
		{
			++Combo;
			bComboQueued = false;
			AttackTime = 0.f;
			bAttackHit = false;
			AttackLength = FMath::Max(PopAnim::Play(GetMesh(), TEXT("Prince"), ComboClips[Combo], false, 1.2f), 0.35f);
			return;
		}
		AttackTime = -1.f;
		Combo = 0;
		RestoreLocomotion();
	}
}

float APopCharacter::TakeDamage(float Damage, const FDamageEvent& Event, AController* Instigator, AActor* Causer)
{
	if (bDead)
	{
		return 0.f;
	}
	if (bBlocking && Causer && FVector::DotProduct(GetActorForwardVector(), (Causer->GetActorLocation() - GetActorLocation()).GetSafeNormal2D()) > 0.3f)
	{
		UE_LOG(LogTemp, Display, TEXT("PopCombat blocked %.0f"), Damage);
		PlayPrinceSound(TEXT("block"));
		return 0.f;
	}
	Health = FMath::Max(0.f, Health - Damage);
	UE_LOG(LogTemp, Display, TEXT("PopCombat prince hit %.0f, health %.0f"), Damage, Health);
	if (Health <= 0.f)
	{
		Die();
	}
	return Damage;
}

void APopCharacter::Landed(const FHitResult& Hit)
{
	Super::Landed(Hit);
	const float Drop = FallStartZ - GetActorLocation().Z;
	if (Drop > 60.f)
	{
		PlaySurfaceSound(true);
	}
	FallTime = 0.f;
	if (Drop > 800.f && !bDead)
	{
		UE_LOG(LogTemp, Display, TEXT("PopCombat fatal fall %.0f cm"), Drop);
		Die();
	}
	else if (Drop > 450.f)
	{
		UGameplayStatics::ApplyDamage(this, (Drop - 450.f) * 0.15f, nullptr, this, UDamageType::StaticClass());
	}
}

void APopCharacter::Die()
{
	bDead = true;
	UE_LOG(LogTemp, Display, TEXT("PopCombat prince died"));
	PlayPrinceSound(TEXT("death"));
	GetCharacterMovement()->DisableMovement();
	PopAnim::Play(GetMesh(), TEXT("Prince"), ClipDeath);
	// original: rewind can undo death; here: restart the level after a moment unless the player rewinds
	FTimerHandle H;
	GetWorldTimerManager().SetTimer(H, FTimerDelegate::CreateWeakLambda(this, [this]()
	{
		if (bDead)
		{
			PopSave::Respawn(this); // last checkpoint / fountain, else the map start
		}
	}), 3.f, false);
}

void APopCharacter::RewindStarted()
{
	if (UPopRewindSubsystem* S = GetWorld()->GetSubsystem<UPopRewindSubsystem>())
	{
		if (bToggleHolds && S->IsRewinding())
		{
			S->StopRewind();
			return;
		}
		if (Traversal && Traversal->IsActive())
		{
			return; // keep it simple: no rewind in the middle of a wall move
		}
		if (S->StartRewind() && bDead)
		{
			bDead = false; // the Dagger undoes the fatal blow
			Health = MaxHealth * 0.5f;
		}
	}
}

void APopCharacter::RewindCompleted()
{
	if (bToggleHolds)
	{
		return;
	}
	if (UPopRewindSubsystem* S = GetWorld()->GetSubsystem<UPopRewindSubsystem>())
	{
		S->StopRewind();
	}
}

void APopCharacter::RestoreLocomotion()
{
	if (LocomotionBlendSpace && GetMesh()->GetSkeletalMeshAsset())
	{
		GetMesh()->PlayAnimation(LocomotionBlendSpace, true);
	}
}

void APopCharacter::PausePressed(const FInputActionValue& Value)
{
	UPopControlsMenu::Toggle(Cast<APlayerController>(Controller));
}

void APopCharacter::ApplyControlSettings()
{
	const UPopControlSettings* S = UPopControlSettings::Get();
	MoveDeadZoneInner = S->MoveDeadZoneInner;
	MoveDeadZoneOuter = S->MoveDeadZoneOuter;
	MoveResponseExponent = S->MoveResponseExponent;
	LookDeadZoneInner = S->LookDeadZoneInner;
	LookExponent = S->LookExponent;
	StickYawRate = BaseYawRate * S->StickSensitivity;
	StickPitchRate = BasePitchRate * S->StickSensitivity;
	MouseSensitivity = S->MouseSensitivity;
	bInvertX = S->bInvertX;
	bInvertY = S->bInvertY;
	bToggleHolds = S->bToggleHolds;
}

void APopCharacter::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (bAutoTest)
	{
		AutoTestTick(DeltaSeconds);
	}
	CombatTick(DeltaSeconds);
	FootstepTick(DeltaSeconds);
	SlowMotionTick(DeltaSeconds); // global dilation x the Prince's custom dilation = 1: this is real time
	// fall damage: a fall of more than 8 m kills (rewind can undo it); falling for 6 s means out of the world
	if (GetCharacterMovement()->IsFalling() && !bDead)
	{
		if (FallTime == 0.f) FallStartZ = GetActorLocation().Z;
		FallStartZ = FMath::Max(FallStartZ, GetActorLocation().Z);
		FallTime += DeltaSeconds;
		if (FallTime > 6.f) { UE_LOG(LogTemp, Display, TEXT("PopCombat fell out of the world")); Die(); }
	}
	else
	{
		FallTime = 0.f;
	}
	if (Traversal)
	{
		Traversal->Tick(DeltaSeconds, LastStick, LastStickWorld);
		// during wall moves bring the camera behind the character unless the player steers it
		if (Traversal->IsActive() && StickLook.IsNearlyZero() && Controller)
		{
			FRotator CR = Controller->GetControlRotation();
			const float TargetYaw = GetActorRotation().Yaw;
			CR.Yaw = FMath::FixedTurn(CR.Yaw, TargetYaw, 240.f * DeltaSeconds);
			CR.Pitch = FMath::FInterpTo(FRotator::NormalizeAxis(CR.Pitch), -20.f, DeltaSeconds, 2.f);
			Controller->SetControlRotation(CR);
		}
	}
	const UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>();
	// narrow beam: balance walk (Prince_ActKitBeam: idle 323, walk 328), capped speed
	const bool bFree = (!Traversal || !Traversal->IsActive()) && !(RS && RS->IsRewinding()) && AttackTime < 0.f && !bBlocking && !bDead;
	const bool bBeam = bFree && Traversal && Traversal->IsOnBeam();
	if (bBeam != bBeamMode)
	{
		bBeamMode = bBeam;
		BeamClip = -1;
		GetCharacterMovement()->MaxWalkSpeed = bBeam ? BeamSpeed : RunSpeed;
		if (!bBeam && bFree)
		{
			RestoreLocomotion();
		}
	}
	if (bBeamMode)
	{
		const int32 C = GetVelocity().Size2D() > 20.f ? 328 : 323;
		if (C != BeamClip)
		{
			BeamClip = C;
			PopAnim::Play(GetMesh(), TEXT("Prince"), C, true, C == 328 ? FMath::Max(GetVelocity().Size2D() / BeamSpeed, 0.4f) : 1.f);
		}
	}
	if (bFree && !bBeamMode)
	{
		if (UAnimSingleNodeInstance* Anim = GetMesh()->GetSingleNodeInstance())
		{
			Anim->SetBlendSpacePosition(FVector(GetVelocity().Size2D(), 0.f, 0.f));
		}
	}
	LastStick = FVector2D::ZeroVector; // input arrives every frame while held
	LastStickWorld = FVector::ZeroVector;
	// Right stick is a rate (degrees/second), applied per frame; response curve on the magnitude.
	const FVector2D S = PopMoveMath::RadialDeadZone(StickLook, LookDeadZoneInner, 0.95f);
	const float Mag = S.Size();
	if (Mag > 0.f)
	{
		const FVector2D Curved = S / Mag * FMath::Pow(Mag, LookExponent);
		AddControllerYawInput((bInvertX ? -Curved.X : Curved.X) * StickYawRate * DeltaSeconds);
		AddControllerPitchInput((bInvertY ? Curved.Y : -Curved.Y) * StickPitchRate * DeltaSeconds);
	}
}

float APopCharacter::GetSpeedFraction() const
{
	return GetVelocity().Size2D() / FMath::Max(RunSpeed, 1.f);
}

void APopCharacter::LoadSurfaces()
{
	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *(FPaths::ProjectConfigDir() / TEXT("PopSurfaces.json"))))
	{
		return;
	}
	TSharedPtr<FJsonObject> Root;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid())
	{
		return;
	}
	for (const auto& Pair : Root->Values)
	{
		const TSharedPtr<FJsonObject> S = Pair.Value->AsObject();
		const int32 Type = S->GetIntegerField(TEXT("surface_type"));
		for (const TSharedPtr<FJsonValue>& V : S->GetArrayField(TEXT("steps"))) StepSounds.FindOrAdd(Type).Add(V->AsString());
		for (const TSharedPtr<FJsonValue>& V : S->GetArrayField(TEXT("landings"))) LandSounds.FindOrAdd(Type).Add(V->AsString());
	}
}

void APopCharacter::PlaySurfaceSound(bool bLanding)
{
	FHitResult Hit;
	FCollisionQueryParams Q(SCENE_QUERY_STAT(PopStep), true, this); // complex: per-triangle physical material
	Q.bReturnPhysicalMaterial = true;
	const FVector Feet = GetActorLocation() - FVector(0.f, 0.f, GetCapsuleComponent()->GetScaledCapsuleHalfHeight() - 10.f);
	if (!GetWorld()->LineTraceSingleByChannel(Hit, Feet, Feet - FVector(0.f, 0.f, 60.f), ECC_Visibility, Q))
	{
		return;
	}
	const int32 Type = Hit.PhysMaterial.IsValid() ? (int32)Hit.PhysMaterial->SurfaceType.GetValue() : 0;
	const TArray<FString>* List = (bLanding ? LandSounds : StepSounds).Find(Type ? Type : 1);
	if (!List || List->IsEmpty())
	{
		List = (bLanding ? LandSounds : StepSounds).Find(1); // stone
	}
	if (!List || List->IsEmpty())
	{
		return;
	}
	const FString& Path = (*List)[FMath::RandRange(0, List->Num() - 1)];
	if (USoundBase* Snd = LoadObject<USoundBase>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn))
	{
		UGameplayStatics::PlaySoundAtLocation(this, Snd, Hit.ImpactPoint, bLanding ? 0.9f : 0.55f, FMath::FRandRange(0.94f, 1.06f));
		if (bAutoTest) UE_LOG(LogTemp, Display, TEXT("PopStep surface %d %s"), Type, *Path);
	}
}

void APopCharacter::FootstepTick(float Dt)
{
	const float Speed = GetVelocity().Size2D();
	if (!GetCharacterMovement()->IsMovingOnGround() || Speed < 40.f || bDead)
	{
		StepTimer = 0.f;
		return;
	}
	StepTimer -= Dt;
	if (StepTimer <= 0.f)
	{
		PlaySurfaceSound(false);
		// cadence from the clips: run ~3 steps/s, jog ~2.4, walk ~1.7
		StepTimer = Speed > 400.f ? 0.32f : Speed > 150.f ? 0.42f : 0.6f;
	}
}

void APopCharacter::PlayPrinceSound(const TCHAR* Kind)
{
	// sounds the Prince's AI code plays (Config/PopPrinceSounds.json, tools/sound_tables.py), loaded once
	static TSharedPtr<FJsonObject> Table;
	static bool bLoaded = false;
	if (!bLoaded)
	{
		bLoaded = true;
		FString Text;
		if (FFileHelper::LoadFileToString(Text, *(FPaths::ProjectConfigDir() / TEXT("PopPrinceSounds.json"))))
		{
			FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Table);
		}
	}
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (!Table.IsValid() || !Table->TryGetArrayField(Kind, List) || List->IsEmpty())
	{
		return;
	}
	const FString Path = (*List)[FMath::RandRange(0, List->Num() - 1)]->AsString();
	if (USoundBase* Snd = LoadObject<USoundBase>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn))
	{
		UGameplayStatics::PlaySoundAtLocation(this, Snd, GetActorLocation(), 0.9f, FMath::FRandRange(0.97f, 1.03f));
		if (bAutoTest) UE_LOG(LogTemp, Display, TEXT("PopCombat sound %s %s"), Kind, *Path);
	}
}

void APopCharacter::SlowMotionPressed()
{
	UPopRewindSubsystem* RS = GetWorld()->GetSubsystem<UPopRewindSubsystem>();
	if (bSlowMo || bDead || !RS || RS->SandTanks <= 0 || RS->IsRewinding())
	{
		return;
	}
	RS->SandTanks--;
	bSlowMo = true;
	SlowTime = 0.f;
	PlayPrinceSound(TEXT("slowmo"));
	UE_LOG(LogTemp, Display, TEXT("PopRewind slow motion on (sand tanks %d)"), RS->SandTanks);
}

void APopCharacter::SlowMotionTick(float RealDt)
{
	if (!bSlowMo && SlowFactor >= 1.f)
	{
		return;
	}
	if (bSlowMo)
	{
		SlowTime += RealDt;
		SlowFactor = FMath::Max(SlowFactor - 2.f * RealDt, 0.4f);
		if (SlowTime >= 10.f || bDead)
		{
			bSlowMo = false;
			PlayPrinceSound(TEXT("slowmo"));
			UE_LOG(LogTemp, Display, TEXT("PopRewind slow motion off"));
		}
	}
	else
	{
		SlowFactor = FMath::Min(SlowFactor + 2.f * RealDt, 1.f);
	}
	UGameplayStatics::SetGlobalTimeDilation(this, SlowFactor);
	CustomTimeDilation = 1.f / SlowFactor; // the Prince moves at his normal speed
}
