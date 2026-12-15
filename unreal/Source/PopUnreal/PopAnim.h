// Clip helpers: characters play imported clips by number (act_N) in a single-node animation instance.
#pragma once

#include "Animation/AnimSequence.h"
#include "Components/SkeletalMeshComponent.h"
#include "CoreMinimal.h"

namespace PopAnim
{
	/** /Game/Pop/Characters/<Char>/SkeletalMeshes/<Char>act_NNN[_0]; nullptr if missing. */
	inline UAnimSequence* Clip(const TCHAR* Char, int32 N)
	{
		for (const TCHAR* Suffix : {TEXT(""), TEXT("_0")})
		{
			const FString Name = FString::Printf(TEXT("%sact_%03d%s"), Char, N, Suffix);
			const FString Path = FString::Printf(TEXT("/Game/Pop/Characters/%s/SkeletalMeshes/%s.%s"), Char, *Name, *Name);
			if (UAnimSequence* S = LoadObject<UAnimSequence>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn))
			{
				return S;
			}
		}
		return nullptr;
	}

	/** Play a clip; returns its length in seconds (0 if missing). */
	inline float Play(USkeletalMeshComponent* Mesh, const TCHAR* Char, int32 N, bool bLoop = false, float Rate = 1.f)
	{
		UAnimSequence* S = Clip(Char, N);
		if (!S || !Mesh)
		{
			return 0.f;
		}
		Mesh->PlayAnimation(S, bLoop);
		Mesh->SetPlayRate(Rate);
		return S->GetPlayLength() / FMath::Max(Rate, 0.01f);
	}
}
