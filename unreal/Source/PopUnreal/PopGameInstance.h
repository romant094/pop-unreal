// Survives map changes: the player's transform when walking through a portal (maps share one world coordinate
// space, so the next map continues at the same spot) and the sand tanks.
#pragma once

#include "CoreMinimal.h"
#include "Engine/GameInstance.h"
#include "PopGameInstance.generated.h"

UCLASS()
class POPUNREAL_API UPopGameInstance : public UGameInstance
{
	GENERATED_BODY()

public:
	bool bHasPendingTransform = false;
	FTransform PendingTransform;
	FRotator PendingControlRotation;
	int32 SandTanks = -1;
	float Health = -1.f;
};
