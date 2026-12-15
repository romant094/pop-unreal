#include "PopControlSettings.h"

#include "Engine/LocalPlayer.h"
#include "EnhancedInputSubsystems.h"
#include "GameplayTagContainer.h"
#include "UserSettings/EnhancedInputUserSettings.h"

void UPopControlSettings::ResetToDefaults()
{
	// Get() returns the config-backed CDO itself, so restore the compiled-in values explicitly
	MoveDeadZoneInner = 0.18f; MoveDeadZoneOuter = 0.95f; MoveResponseExponent = 1.3f;
	LookDeadZoneInner = 0.12f; LookExponent = 1.6f; StickSensitivity = 1.f; MouseSensitivity = 1.f;
	bInvertX = false; bInvertY = false; bVibration = true; VibrationStrength = 1.f; bToggleHolds = false;
	Preset = EPopLayoutPreset::Default; GlyphStyle = EPopGlyphStyle::Auto;
}

namespace
{
	UEnhancedInputUserSettings* Settings(ULocalPlayer* LP)
	{
		if (UEnhancedInputLocalPlayerSubsystem* Sub = LP ? LP->GetSubsystem<UEnhancedInputLocalPlayerSubsystem>() : nullptr)
		{
			return Sub->GetUserSettings();
		}
		return nullptr;
	}

	struct FPresetKey { const TCHAR* Mapping; const TCHAR* Key; };

	// Default = the layout of docs/input-and-movement.md (assets from tools/ue_input.py)
	const FPresetKey DefaultPad[] = {
		{TEXT("Move_Pad"), TEXT("Gamepad_Left2D")}, {TEXT("LookStick_Pad"), TEXT("Gamepad_Right2D")},
		{TEXT("Jump_Pad"), TEXT("Gamepad_FaceButton_Bottom")}, {TEXT("Attack_Pad"), TEXT("Gamepad_FaceButton_Left")},
		{TEXT("Roll_Pad"), TEXT("Gamepad_FaceButton_Right")}, {TEXT("Vault_Pad"), TEXT("Gamepad_FaceButton_Top")},
		{TEXT("Rewind_Pad"), TEXT("Gamepad_RightTrigger")}, {TEXT("Block_Pad"), TEXT("Gamepad_LeftTrigger")},
		{TEXT("SlowMotion_Pad"), TEXT("Gamepad_RightShoulder")}, {TEXT("CenterCamera_Pad"), TEXT("Gamepad_LeftShoulder")},
		{TEXT("FirstPerson_Pad"), TEXT("Gamepad_RightThumbstick")}, {TEXT("Map_Pad"), TEXT("Gamepad_Special_Left")},
		{TEXT("Pause_Pad"), TEXT("Gamepad_Special_Right")}};
	// Classic PoP: close to the 2003 console layout (dagger / rewind on L1, wall run / roll on R1, block on R2)
	const FPresetKey ClassicPad[] = {
		{TEXT("Rewind_Pad"), TEXT("Gamepad_LeftShoulder")}, {TEXT("Roll_Pad"), TEXT("Gamepad_RightShoulder")},
		{TEXT("Block_Pad"), TEXT("Gamepad_RightTrigger")}, {TEXT("CenterCamera_Pad"), TEXT("Gamepad_LeftTrigger")},
		{TEXT("SlowMotion_Pad"), TEXT("Gamepad_FaceButton_Right")}};
	// Left-handed: sticks swapped
	const FPresetKey LeftPad[] = {
		{TEXT("Move_Pad"), TEXT("Gamepad_Right2D")}, {TEXT("LookStick_Pad"), TEXT("Gamepad_Left2D")}};

	template <int32 N>
	void ApplyKeys(ULocalPlayer* LP, const FPresetKey (&Keys)[N])
	{
		for (const FPresetKey& K : Keys)
		{
			PopInputRemap::Rebind(LP, K.Mapping, FKey(K.Key));
		}
	}
}

bool PopInputRemap::Rebind(ULocalPlayer* LP, FName MappingName, const FKey& Key)
{
	UEnhancedInputUserSettings* S = Settings(LP);
	if (!S || !Key.IsValid())
	{
		return false;
	}
	FMapPlayerKeyArgs Args;
	Args.MappingName = MappingName;
	Args.Slot = EPlayerMappableKeySlot::First;
	Args.NewKey = Key;
	FGameplayTagContainer Failure;
	S->MapPlayerKey(Args, Failure);
	S->ApplySettings();
	S->SaveSettings();
	return Failure.IsEmpty();
}

FKey PopInputRemap::CurrentKey(ULocalPlayer* LP, FName MappingName)
{
	if (UEnhancedInputUserSettings* S = Settings(LP))
	{
		for (const FPlayerKeyMapping& M : S->FindMappingsInRow(MappingName))
		{
			if (M.GetSlot() == EPlayerMappableKeySlot::First)
			{
				return M.GetCurrentKey();
			}
		}
	}
	return EKeys::Invalid;
}

void PopInputRemap::ResetAll(ULocalPlayer* LP)
{
	if (UEnhancedInputUserSettings* S = Settings(LP))
	{
		FGameplayTagContainer Failure;
		S->ResetKeyProfileIdToDefault(S->GetActiveKeyProfileId(), Failure);
		S->ApplySettings();
		S->SaveSettings();
	}
}

void PopInputRemap::ApplyPreset(ULocalPlayer* LP, EPopLayoutPreset Preset)
{
	ResetAll(LP);
	ApplyKeys(LP, DefaultPad);
	if (Preset == EPopLayoutPreset::ClassicPoP)
	{
		ApplyKeys(LP, ClassicPad);
	}
	else if (Preset == EPopLayoutPreset::LeftHanded)
	{
		ApplyKeys(LP, LeftPad);
	}
	UPopControlSettings::Get()->Preset = Preset;
	UPopControlSettings::Get()->Save();
}

FText PopInputRemap::KeyLabel(const FKey& Key, EPopGlyphStyle Style)
{
	struct FLabel { const TCHAR* Key; const TCHAR* PS; const TCHAR* Xbox; };
	static const FLabel Labels[] = {
		{TEXT("Gamepad_FaceButton_Bottom"), TEXT("Cross"), TEXT("A")}, {TEXT("Gamepad_FaceButton_Right"), TEXT("Circle"), TEXT("B")},
		{TEXT("Gamepad_FaceButton_Left"), TEXT("Square"), TEXT("X")}, {TEXT("Gamepad_FaceButton_Top"), TEXT("Triangle"), TEXT("Y")},
		{TEXT("Gamepad_LeftShoulder"), TEXT("L1"), TEXT("LB")}, {TEXT("Gamepad_RightShoulder"), TEXT("R1"), TEXT("RB")},
		{TEXT("Gamepad_LeftTrigger"), TEXT("L2"), TEXT("LT")}, {TEXT("Gamepad_RightTrigger"), TEXT("R2"), TEXT("RT")},
		{TEXT("Gamepad_LeftThumbstick"), TEXT("L3"), TEXT("LS")}, {TEXT("Gamepad_RightThumbstick"), TEXT("R3"), TEXT("RS")},
		{TEXT("Gamepad_Special_Left"), TEXT("Touchpad"), TEXT("View")}, {TEXT("Gamepad_Special_Right"), TEXT("Options"), TEXT("Menu")},
		{TEXT("Gamepad_Left2D"), TEXT("Left stick"), TEXT("Left stick")}, {TEXT("Gamepad_Right2D"), TEXT("Right stick"), TEXT("Right stick")},
		{TEXT("Gamepad_DPad_Up"), TEXT("D-pad up"), TEXT("D-pad up")}, {TEXT("Gamepad_DPad_Down"), TEXT("D-pad down"), TEXT("D-pad down")},
		{TEXT("Gamepad_DPad_Left"), TEXT("D-pad left"), TEXT("D-pad left")}, {TEXT("Gamepad_DPad_Right"), TEXT("D-pad right"), TEXT("D-pad right")}};
	const FString Name = Key.GetFName().ToString();
	for (const FLabel& L : Labels)
	{
		if (Name == L.Key)
		{
			return FText::FromString(Style == EPopGlyphStyle::Xbox ? L.Xbox : L.PS); // Auto -> PlayStation (owner's pad)
		}
	}
	return Key.IsValid() ? Key.GetDisplayName() : FText::FromString(TEXT("-"));
}
