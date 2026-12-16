#include "PopParticles.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "Kismet/GameplayStatics.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/ConstructorHelpers.h"

namespace
{
TMap<FString, FPopParticleSystem> GSystems;
TSharedPtr<FJsonObject> GTable;

void Load()
{
	static bool bLoaded = false;
	if (bLoaded)
	{
		return;
	}
	bLoaded = true;
	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *(FPaths::ProjectConfigDir() / TEXT("PopParticles.json"))) ||
		!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), GTable) || !GTable.IsValid())
	{
		return;
	}
	const TSharedPtr<FJsonObject>* Systems = nullptr;
	if (!GTable->TryGetObjectField(TEXT("systems"), Systems))
	{
		return;
	}
	auto Pair = [](const TSharedPtr<FJsonObject>& O, const TCHAR* F, FVector2f Def) {
		const TArray<TSharedPtr<FJsonValue>>* A = nullptr;
		return O->TryGetArrayField(F, A) && A->Num() >= 2 ? FVector2f((*A)[0]->AsNumber(), (*A)[1]->AsNumber()) : Def;
	};
	for (const auto& KV : (*Systems)->Values)
	{
		const TSharedPtr<FJsonObject> O = KV.Value->AsObject();
		FPopParticleSystem S;
		S.Max = FMath::Clamp(int32(O->GetNumberField(TEXT("max"))), 1, 400);
		S.Rate = O->GetNumberField(TEXT("rate"));
		S.Speed = Pair(O, TEXT("speed"), S.Speed);
		S.Radius = Pair(O, TEXT("radius"), S.Radius);
		S.Size0 = Pair(O, TEXT("size0"), S.Size0);
		S.Size1 = Pair(O, TEXT("size1"), S.Size1);
		S.Life = Pair(O, TEXT("life"), S.Life);
		const TArray<TSharedPtr<FJsonValue>>* Cols = nullptr;
		if (O->TryGetArrayField(TEXT("colors"), Cols))
		{
			for (int32 I = 0; I < 4 && I < Cols->Num(); ++I)
			{
				const TArray<TSharedPtr<FJsonValue>>& C = (*Cols)[I]->AsArray();
				if (C.Num() == 4) // RGBA bytes (sRGB)
				{
					S.Colors[I] = FLinearColor(FColor(uint8(C[0]->AsNumber()), uint8(C[1]->AsNumber()), uint8(C[2]->AsNumber()), uint8(C[3]->AsNumber())));
				}
			}
		}
		O->TryGetStringField(TEXT("texture"), S.Texture);
		const int32 Blend = int32(O->GetNumberField(TEXT("blend")));
		S.bAdditive = Blend == 4 || Blend == 6; // Jade additive blend modes (as in tools/ue_materials.py)
		GSystems.Add(FString(KV.Key), S);
	}
}
}

const FPopParticleSystem* APopParticleEmitter::Get(const FString& Key)
{
	Load();
	return GSystems.Find(Key);
}

FString APopParticleEmitter::Find(const FString& Name, const FString& World)
{
	Load();
	if (!GTable.IsValid())
	{
		return FString();
	}
	const TSharedPtr<FJsonObject>* Templates = nullptr;
	FString Key;
	if (GTable->TryGetObjectField(TEXT("templates"), Templates) && (*Templates)->TryGetStringField(Name, Key))
	{
		return Key;
	}
	const TSharedPtr<FJsonObject>* Worlds = nullptr;
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (GTable->TryGetObjectField(TEXT("worlds"), Worlds) && (*Worlds)->TryGetArrayField(World, List))
	{
		for (const TSharedPtr<FJsonValue>& V : *List)
		{
			const TSharedPtr<FJsonObject> E = V->AsObject();
			if (E->GetStringField(TEXT("name")).Contains(Name))
			{
				return E->GetStringField(TEXT("pag"));
			}
		}
	}
	return FString();
}

APopParticleEmitter::APopParticleEmitter()
{
	PrimaryActorTick.bCanEverTick = true;
	Quads = CreateDefaultSubobject<UInstancedStaticMeshComponent>(TEXT("Quads"));
	RootComponent = Quads;
	Quads->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Quads->CastShadow = false;
	Quads->NumCustomDataFloats = 4;
	Quads->SetUsingAbsoluteLocation(true);
	Quads->SetUsingAbsoluteRotation(true);
	Quads->SetUsingAbsoluteScale(true);
	static ConstructorHelpers::FObjectFinder<UStaticMesh> Plane(TEXT("/Engine/BasicShapes/Plane.Plane"));
	if (Plane.Succeeded())
	{
		Quads->SetStaticMesh(Plane.Object);
	}
}

APopParticleEmitter* APopParticleEmitter::Spawn(UWorld* World, const FString& System, const FVector& Location, bool bBurst, AActor* Follow)
{
	if (!World || System.IsEmpty() || !Get(System))
	{
		return nullptr;
	}
	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SP.bDeferConstruction = true;
	APopParticleEmitter* E = World->SpawnActor<APopParticleEmitter>(Location, FRotator::ZeroRotator, SP);
	if (E)
	{
		E->System = System;
		E->bBurst = bBurst;
		E->Follow = Follow;
		E->bFollowing = Follow != nullptr;
		E->bSpawned = true;
		UGameplayStatics::FinishSpawningActor(E, FTransform(Location));
	}
	return E;
}

void APopParticleEmitter::BeginPlay()
{
	Super::BeginPlay();
	Sys = Get(System);
	if (!Sys)
	{
		SetActorTickEnabled(false);
		return;
	}
	UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, Sys->bAdditive ? TEXT("/Game/Pop/FX/Particles/M_PopParticleAdd") : TEXT("/Game/Pop/FX/Particles/M_PopParticle"),
		nullptr, LOAD_Quiet | LOAD_NoWarn);
	if (Base)
	{
		UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(Base, this);
		if (UTexture2D* T = Sys->Texture.IsEmpty() ? nullptr : LoadObject<UTexture2D>(nullptr, *(TEXT("/Game/Pop/Textures/") + Sys->Texture), nullptr, LOAD_Quiet | LOAD_NoWarn))
		{
			M->SetTextureParameterValue(TEXT("Tex"), T);
		}
		Quads->SetMaterial(0, M);
	}
	if (bAutoFire || bSpawned)
	{
		Fire();
	}
	static int32 Logged = 0;
	if (Logged++ < 3)
	{
		UE_LOG(LogTemp, Display, TEXT("PopParticles %s: system %s max %d rate %.1f life %.2f size %.2f tex %s material %d"), *GetName(), *System, Sys->Max, Sys->Rate,
			Sys->Life.Y, Sys->Size0.Y, *Sys->Texture, Base != nullptr);
	}
}

void APopParticleEmitter::Fire()
{
	bEmitting = true;
	BurstLeft = Sys ? Sys->Max : 0;
}

void APopParticleEmitter::Emit()
{
	if (Ps.Num() >= Sys->Max)
	{
		return;
	}
	FParticle P;
	const float R = FMath::FRandRange(Sys->Radius.X, Sys->Radius.Y) * 100.f;
	P.Pos = GetActorLocation() + FMath::VRand() * R * FMath::FRand();
	P.Vel = FMath::VRand() * FMath::FRandRange(Sys->Speed.X, Sys->Speed.Y) * 100.f;
	P.Age = 0.f;
	P.Life = FMath::Max(0.05f, FMath::FRandRange(Sys->Life.X, Sys->Life.Y));
	P.S0 = FMath::FRandRange(Sys->Size0.X, Sys->Size0.Y);
	P.S1 = FMath::FRandRange(Sys->Size1.X, Sys->Size1.Y);
	Ps.Add(P);
}

void APopParticleEmitter::Tick(float Dt)
{
	Super::Tick(Dt);
	if (AActor* F = Follow.Get())
	{
		SetActorLocation(F->GetActorLocation());
	}
	else if (bFollowing)
	{
		bEmitting = false; // the projectile is gone: the trail fades out
	}
	if (bEmitting)
	{
		if (bBurst)
		{
			while (BurstLeft-- > 0)
			{
				Emit();
			}
			bEmitting = false;
		}
		else
		{
			Acc += Dt * Sys->Rate;
			for (; Acc >= 1.f; Acc -= 1.f)
			{
				Emit();
			}
		}
	}
	// age, move (speed slows down over the life), draw
	const APlayerCameraManager* Cam = UGameplayStatics::GetPlayerCameraManager(this, 0);
	const FQuat Face = Cam ? FRotationMatrix::MakeFromZX(-Cam->GetCameraRotation().Vector(), Cam->GetCameraRotation().Quaternion().GetUpVector()).ToQuat() : FQuat::Identity;
	for (int32 I = Ps.Num() - 1; I >= 0; --I)
	{
		FParticle& P = Ps[I];
		P.Age += Dt;
		if (P.Age >= P.Life)
		{
			Ps.RemoveAtSwap(I);
			continue;
		}
		P.Pos += P.Vel * Dt;
		P.Vel *= FMath::Max(0.f, 1.f - 1.5f * Dt);
	}
	Quads->ClearInstances();
	TArray<FTransform> Xf;
	Xf.Reserve(Ps.Num());
	for (const FParticle& P : Ps)
	{
		const float T = P.Age / P.Life;
		Xf.Add(FTransform(Face, P.Pos, FVector(FMath::Lerp(P.S0, P.S1, T))));
	}
	Quads->AddInstances(Xf, false, true);
	for (int32 I = 0; I < Ps.Num(); ++I)
	{
		const float T = Ps[I].Age / Ps[I].Life * 3.f; // 4-key gradient over the life
		const int32 K = FMath::Min(int32(T), 2);
		const FLinearColor C = FMath::Lerp(Sys->Colors[K], Sys->Colors[K + 1], T - K);
		Quads->SetCustomData(I, {C.R, C.G, C.B, C.A}, I == Ps.Num() - 1);
	}
	if (bSpawned && !bEmitting && Ps.IsEmpty() && (bBurst || bFollowing))
	{
		Destroy();
	}
}
