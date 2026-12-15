#include "PopGameMode.h"

#include "PopCharacter.h"

APopGameMode::APopGameMode()
{
	// The character loads its mesh, animation and input assets by path (no Blueprint needed).
	DefaultPawnClass = APopCharacter::StaticClass();
}
