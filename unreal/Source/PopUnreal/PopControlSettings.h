// Per-user control settings (Controls menu): stick dead zones, response curves, camera speed, inversion, vibration,
// layout preset, glyph style. Saved in GameUserSettings.ini; key bindings themselves live in the Enhanced Input user
// settings (key profiles). Defaults: docs/input-and-movement.md.
#pragma once

#include "CoreMinimal.h"
#include "UObject/Object.h"
#include "PopControlSettings.generated.h"

class ULocalPlayer;

UENUM()
enum class EPopGlyphStyle : uint8 { Auto, PlayStation, Xbox };

UENUM()
enum class EPopLayoutPreset : uint8 { Default, ClassicPoP, LeftHanded, Custom };

UCLASS(Config = GameUserSettings)
class POPUNREAL_API UPopControlSettings : public UObject
{
	GENERATED_BODY()

public:
	static UPopControlSettings* Get() { return GetMutableDefault<UPopControlSettings>(); }
	void Save() { SaveConfig(); }
	void ResetToDefaults();

	UPROPERTY(Config) float MoveDeadZoneInner = 0.18f;
	UPROPERTY(Config) float MoveDeadZoneOuter = 0.95f;
	UPROPERTY(Config) float MoveResponseExponent = 1.3f;
	UPROPERTY(Config) float LookDeadZoneInner = 0.12f;
	UPROPERTY(Config) float LookExponent = 1.6f;
	/** Multiplier on the default right-stick turn rates (0.5 .. 2). */
	UPROPERTY(Config) float StickSensitivity = 1.f;
	UPROPERTY(Config) float MouseSensitivity = 1.f;
	UPROPERTY(Config) bool bInvertX = false;
	UPROPERTY(Config) bool bInvertY = false;
	UPROPERTY(Config) bool bVibration = true;
	UPROPERTY(Config) float VibrationStrength = 1.f;
	/** Keyboard walk modifier and long-hold actions (rewind, block): hold (false) or toggle (true). */
	UPROPERTY(Config) bool bToggleHolds = false;
	UPROPERTY(Config) EPopLayoutPreset Preset = EPopLayoutPreset::Default;
	UPROPERTY(Config) EPopGlyphStyle GlyphStyle = EPopGlyphStyle::Auto;
};

/** Key bindings through UEnhancedInputUserSettings (per user key profile; mapping names "<Action>_Pad"/"_KBM*"). */
namespace PopInputRemap
{
	POPUNREAL_API bool Rebind(ULocalPlayer* LP, FName MappingName, const FKey& Key);
	POPUNREAL_API FKey CurrentKey(ULocalPlayer* LP, FName MappingName);
	POPUNREAL_API void ApplyPreset(ULocalPlayer* LP, EPopLayoutPreset Preset);
	POPUNREAL_API void ResetAll(ULocalPlayer* LP);
	/** Button label in the chosen style (PS5: Cross, Circle, L1 ...; Xbox: A, B, LB ...; keyboard: key name). */
	POPUNREAL_API FText KeyLabel(const FKey& Key, EPopGlyphStyle Style);
}
