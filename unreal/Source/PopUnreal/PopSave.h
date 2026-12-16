// Saving (original: drinking at a fountain saves the game; checkpoints are respawn points). Fountains write the
// save slot "PopSave" (map, place, health, sand); checkpoints and fountains set the respawn point used after death;
// -PopContinue (tools/play.sh) starts from the save.
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/SaveGame.h"
#include "PopSave.generated.h"

UCLASS()
class POPUNREAL_API UPopSaveGame : public USaveGame
{
	GENERATED_BODY()

public:
	UPROPERTY() FString Map;
	UPROPERTY() FTransform Transform;
	UPROPERTY() FRotator ControlRotation;
	UPROPERTY() float Health = 100.f;
	UPROPERTY() int32 SandTanks = 2;

	static constexpr const TCHAR* Slot = TEXT("PopSave");
};

class APopCharacter;

namespace PopSave
{
	/** Save the player's state at a fountain; also becomes the respawn point. */
	POPUNREAL_API void Save(APopCharacter* P);
	/** Remember a respawn point (checkpoint) for this session. */
	POPUNREAL_API void SetRespawn(APopCharacter* P);
	/** After death: reload at the respawn point of this map (or the map start). */
	POPUNREAL_API void Respawn(APopCharacter* P);
	/** -PopContinue at startup: go to the saved place; returns true if a level change was started. */
	POPUNREAL_API bool Continue(APopCharacter* P);
}
