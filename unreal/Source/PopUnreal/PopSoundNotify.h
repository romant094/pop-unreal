// Animation sound event from the game data with all variants of a random group (tools/anim_sounds.py): plays one
// variant at random, like the bank's random group does (tools/ue_anim_sounds.py).
#pragma once

#include "Animation/AnimNotifies/AnimNotify.h"
#include "CoreMinimal.h"
#include "PopSoundNotify.generated.h"

class USoundBase;

UCLASS(meta = (DisplayName = "Pop Play Sound (random variant)"))
class UPopSoundNotify : public UAnimNotify
{
	GENERATED_BODY()
public:
	UPROPERTY(EditAnywhere, Category = "Pop") TArray<TObjectPtr<USoundBase>> Sounds;

	virtual void Notify(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation, const FAnimNotifyEventReference& EventReference) override;
	virtual FString GetNotifyName_Implementation() const override { return TEXT("PopSound"); }
};
