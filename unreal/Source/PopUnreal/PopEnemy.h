// Sand creatures and guards (Phase 3.4; type = CharacterName, table in PopEnemy.cpp): chase, attack, hurt, knocked down; a downed creature gets up again unless the Prince
// stabs it with the Dagger (absorbing its sand). Simple state machine, no behaviour tree (few, simple enemies).
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Character.h"
#include "PopEnemy.generated.h"

UENUM()
enum class EPopEnemyState : uint8 { Idle, Chase, Attack, Hurt, Downed, Dead, Frozen };

UCLASS()
class POPUNREAL_API APopEnemy : public ACharacter
{
	GENERATED_BODY()

public:
	APopEnemy();
	virtual void Tick(float Dt) override;
	virtual float TakeDamage(float Damage, const FDamageEvent& Event, AController* Instigator, AActor* Causer) override;

	bool IsDowned() const { return State == EPopEnemyState::Downed; }
	/** Dagger finisher: returns true if the creature was absorbed. */
	bool Absorb();
	/** Dagger freeze (Prince_Bhv_FreezeAttack + SandWave): frozen in place; a sword hit shatters it. */
	void Freeze(float Seconds);
	EPopEnemyState GetState() const { return State; }
	const TCHAR* StateName() const;

	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") float MaxHealth = 60.f;
	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") float SightRange = 1800.f;
	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") float AttackRange = 170.f;
	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") float AttackDamage = 15.f;
	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") float AttackCooldown = 2.2f;
	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") float DownedTime = 4.f;
	UPROPERTY(EditAnywhere, Category = "Pop|Enemy") FString CharacterName = TEXT("SandMan_01");

protected:
	virtual void BeginPlay() override;

private:
	void SetState(EPopEnemyState S, int32 Clip = -1, bool bLoop = false);
	void RestoreLocomotion();
	class APawn* Target() const;
	bool AttackSlotFree() const;
	void PlayVoice(const TCHAR* Kind);
	static constexpr int32 MaxAttackers = 2;

	EPopEnemyState State = EPopEnemyState::Idle;
	float Health = 60.f;
	float StateTime = 0.f;
	float StateLength = 0.f;
	float Cooldown = 0.f;
	bool bHitDone = false;
	int32 AttackA = 50, AttackB = 120; // clip numbers (-1: no clip, bite on contact)
	int32 HurtClip = 23, DownClip = 7, BlockClip = -1;
	bool bBoss = false;
	bool bFlying = false;
	UPROPERTY() TObjectPtr<class UBlendSpace> Locomotion;
	UPROPERTY(VisibleAnywhere) TObjectPtr<class UPopRewindComponent> Rewind;
};
