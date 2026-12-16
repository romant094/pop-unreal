#include "PopSoundNotify.h"

#include "Components/SkeletalMeshComponent.h"
#include "Kismet/GameplayStatics.h"
#include "Sound/SoundBase.h"

void UPopSoundNotify::Notify(USkeletalMeshComponent* MeshComp, UAnimSequenceBase* Animation, const FAnimNotifyEventReference& EventReference)
{
	Super::Notify(MeshComp, Animation, EventReference);
	if (!MeshComp || Sounds.IsEmpty())
	{
		return;
	}
	if (USoundBase* S = Sounds[FMath::RandRange(0, Sounds.Num() - 1)])
	{
		if (MeshComp->GetWorld() && MeshComp->GetWorld()->IsGameWorld())
		{
			UGameplayStatics::SpawnSoundAttached(S, MeshComp);
		}
		else
		{
			UGameplayStatics::PlaySound2D(MeshComp, S); // editor preview
		}
	}
}
