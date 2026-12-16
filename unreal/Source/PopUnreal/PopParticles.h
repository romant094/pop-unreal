// Particle emitters from the game data (tools/particles.py -> Config/PopParticles.json): Jade particle generators
// (smoke, fire, dust, water mist ...) simulated on the CPU and drawn as camera-facing quads (one instanced plane
// mesh per emitter, per-instance colour in custom data 0..3), with the generator's own texture and colour gradient.
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "PopParticles.generated.h"

class UInstancedStaticMeshComponent;

struct FPopParticleSystem
{
	int32 Max = 16;
	float Rate = 5.f;
	FVector2f Speed = FVector2f::ZeroVector, Radius = FVector2f::ZeroVector, Size0 = FVector2f(1.f), Size1 = FVector2f(1.f), Life = FVector2f(1.f);
	FLinearColor Colors[4];
	FString Texture;
	bool bAdditive = false;
};

UCLASS()
class APopParticleEmitter : public AActor
{
	GENERATED_BODY()
public:
	APopParticleEmitter();

	/** Generator key (hex) in Config/PopParticles.json. */
	UPROPERTY(EditAnywhere, Category = "Pop") FString System;
	/** One-shot effect (breakage, death, impact): emits its particle count when fired instead of continuously. */
	UPROPERTY(EditAnywhere, Category = "Pop") bool bBurst = false;
	/** Emit right away (ambient emitters, spawned bursts). */
	UPROPERTY(EditAnywhere, Category = "Pop") bool bAutoFire = true;

	void Fire();
	void StopEmitting() { bEmitting = false; }

	/** Spawns an emitter for a generator; Follow = the emitter rides on that actor (projectile trails). */
	static APopParticleEmitter* Spawn(UWorld* World, const FString& System, const FVector& Location, bool bBurst, AActor* Follow = nullptr);
	/** Generator key of a template / world emitter (by gao name prefix) from Config/PopParticles.json. */
	static FString Find(const FString& Name, const FString& World = FString());
	static const FPopParticleSystem* Get(const FString& Key);

	virtual void BeginPlay() override;
	virtual void Tick(float Dt) override;

private:
	struct FParticle { FVector Pos, Vel; float Age, Life, S0, S1; };
	UPROPERTY() TObjectPtr<UInstancedStaticMeshComponent> Quads;
	TArray<FParticle> Ps;
	const FPopParticleSystem* Sys = nullptr;
	TWeakObjectPtr<AActor> Follow;
	float Acc = 0.f;
	int32 BurstLeft = 0;
	bool bEmitting = false;
	bool bSpawned = false;
	bool bFollowing = false;
	void Emit();
};
