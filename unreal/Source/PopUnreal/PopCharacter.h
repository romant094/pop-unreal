// Player character: camera-relative analog movement (speed from stick deflection), orbit camera, Enhanced Input.
// Requirements and defaults: docs/input-and-movement.md. Input assets: /Game/Pop/Input (tools/ue_input.py).
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Character.h"
#include "PopCharacter.generated.h"

class UCameraComponent;
class USpringArmComponent;
class UInputAction;
class UInputMappingContext;
struct FInputActionValue;

UCLASS(Config = Game)
class POPUNREAL_API APopCharacter : public ACharacter
{
	GENERATED_BODY()

public:
	APopCharacter();

	virtual void Tick(float DeltaSeconds) override;

	virtual float TakeDamage(float Damage, const FDamageEvent& Event, AController* Instigator, AActor* Causer) override;

	UPROPERTY(EditAnywhere, Category = "Pop|Combat") float MaxHealth = 100.f;
	UPROPERTY(VisibleAnywhere, Category = "Pop|Combat") float Health = 100.f;
	UPROPERTY(EditAnywhere, Category = "Pop|Combat") float AttackDamage = 25.f;
	bool IsBlocking() const { return bBlocking; }

	/** Back to the speed-driven locomotion blend space (after a traversal clip). */
	void RestoreLocomotion();
	class UPopHud* GetHud() const { return Hud; }
	/** Prince sounds from his AI code: hit, block, attack_voice, death, push (PopPrinceSounds.json). */
	void PlayPrinceSound(const TCHAR* Kind);
	/** Dagger power "slow time" (Prince_Bhv_BeforeMainTrack): one sand tank, time factor ramps 2/s down to 0.4,
	at most 10 s, then back up; the Prince keeps his own speed. */
	void SlowMotionPressed();
	void SlowMotionTick(float RealDt);
	bool bSlowMo = false;
	float SlowFactor = 1.f, SlowTime = 0.f;

	/** Copy the per-user Controls settings (UPopControlSettings) into the tuning values below. */
	void ApplyControlSettings();

	/** Current speed fraction 0..1 of RunSpeed (for animation / debugging). */
	UFUNCTION(BlueprintPure, Category = "Pop|Movement")
	float GetSpeedFraction() const;

	// --- movement tuning (reference speeds from the original clips: walk 0.77, jog 3.3, run 5.2 m/s) ---
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Movement") float RunSpeed = 520.f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Movement") float MinAnalogSpeed = 40.f;
	/** Keyboard walk modifier: fraction of RunSpeed while held (0.77 / 5.2). */
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Movement") float WalkFraction = 0.15f;

	// --- player settings (exposed in the Controls menu later; saved per user) ---
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float MoveDeadZoneInner = 0.18f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float MoveDeadZoneOuter = 0.95f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float MoveResponseExponent = 1.3f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float MovePlateau = 0.92f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float LookDeadZoneInner = 0.12f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float LookExponent = 1.6f;
	/** Right stick turn rate, degrees per second at full deflection. */
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float StickYawRate = 200.f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float StickPitchRate = 130.f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") float MouseSensitivity = 1.f;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") bool bInvertY = false;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Input") bool bInvertX = false;

	// --- visuals (loaded from /Game/Pop/Characters/Prince when the mesh is not set; tools/ue_prince.py) ---
	UPROPERTY(EditAnywhere, Category = "Pop|Visual") TObjectPtr<class UBlendSpace> LocomotionBlendSpace;
	UPROPERTY(EditAnywhere, Config, Category = "Pop|Visual") float MeshYawOffset = -90.f;

	// --- input assets (loaded from /Game/Pop/Input when not set) ---
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputMappingContext> GameplayContext;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> MoveAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> LookMouseAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> LookStickAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> JumpAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> WalkAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> PauseAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> RollAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> RewindAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> SlowMotionAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> AttackAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> BlockAction;
	UPROPERTY(EditAnywhere, Category = "Pop|Input") TObjectPtr<UInputAction> DaggerAction;

protected:
	virtual void BeginPlay() override;
	virtual void SetupPlayerInputComponent(UInputComponent* PlayerInputComponent) override;
	virtual void NotifyControllerChanged() override;

	UPROPERTY(VisibleAnywhere, Category = "Pop|Camera") TObjectPtr<USpringArmComponent> CameraBoom;
	UPROPERTY(VisibleAnywhere, Category = "Pop|Camera") TObjectPtr<UCameraComponent> FollowCamera;

private:
	void Move(const FInputActionValue& Value);
	void ApplyMoveInput(FVector2D In);
	/** -PopAutoTest: scripted stick input, in-engine screenshots (-PopShotDir=), speed log, then quit. */
	void AutoTestTick(float DeltaSeconds);
	bool bAutoTest = false;
	float AutoTime = 0.f;
	int32 AutoShot = 0;
	float AutoNextLog = 0.f;
	void MoveCompleted(const FInputActionValue& Value);
	void LookMouse(const FInputActionValue& Value);
	void LookStick(const FInputActionValue& Value);
	void LookStickCompleted(const FInputActionValue& Value);
	void WalkStarted(const FInputActionValue& Value);
	void WalkCompleted(const FInputActionValue& Value);
	void PausePressed(const FInputActionValue& Value);
	void JumpPressed();
	void JumpReleased();
	void RollPressed();
	void AttackPressed();
	void BlockStarted();
	void BlockCompleted();
	void DaggerPressed();
	void CombatTick(float Dt);
	// footsteps per walking surface (Config/PopSurfaces.json from tools/sound_tables.py; surface = physical material
	// of the collision section under the feet, set by tools/ue_collision.py)
	void LoadSurfaces();
	void FootstepTick(float Dt);
	void PlaySurfaceSound(bool bLanding);
	TMap<int32, TArray<FString>> StepSounds, LandSounds; // surface type -> sound wave paths
	float StepTimer = 0.f;
	void Die();
	int32 Combo = 0;
	float AttackTime = -1.f;     // time into the current swing, <0 = not attacking
	float AttackLength = 0.f;
	bool bAttackHit = false;
	bool bComboQueued = false;
	bool bBlocking = false;
	bool bDead = false;
	float FallStartZ = 0.f;
	float FallTime = 0.f;
	virtual void Landed(const FHitResult& Hit) override;
	UPROPERTY() TObjectPtr<class UPopHud> Hud;
	void RewindStarted();
	void RewindCompleted();
	UPROPERTY(VisibleAnywhere, Category = "Pop|Rewind") TObjectPtr<class UPopRewindComponent> Rewind;
	TSharedPtr<class FPopTraversal> Traversal;
	bool bBeamMode = false;
	float JumpAtX = -130.f; // autotest: "jumpatpole" jumps when the character passes this X
	int32 BeamClip = -1;
	float BeamSpeed = 160.f; // act_328: 1.15 m in 0.73 s
	FVector2D LastStick = FVector2D::ZeroVector;
	FVector LastStickWorld = FVector::ZeroVector;
	bool bParkourTest = false;
	bool bRunJumpDone = false;
	FString ParkourScenario;
	float BaseYawRate = 200.f, BasePitchRate = 130.f;
	bool bToggleHolds = false;
	void LoadDefaultInputAssets();
	void SetupVisuals();

	FVector2D StickLook = FVector2D::ZeroVector;
	bool bWalkHeld = false;
};
