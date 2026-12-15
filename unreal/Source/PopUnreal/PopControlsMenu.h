// Pause menu with the Controls screen, built in C++ (no Blueprint): rebind every action per device (gamepad /
// keyboard), layout presets, stick dead zones and curves, camera speed, inversion, vibration, glyph style, reset.
// Fully usable with the gamepad (focus navigation; Circle/B or Options/Esc closes).
#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "InputCoreTypes.h"
#include "PopControlsMenu.generated.h"

class UInputKeySelector;
class USlider;
class UTextBlock;
class UVerticalBox;
struct FInputChord;

UENUM()
enum class EPopRowKind : uint8 { Key, Slider, Toggle, Button };

/** One row of the menu; handles its own widget delegates (dynamic delegates cannot capture). */
UCLASS()
class POPUNREAL_API UPopSettingRow : public UUserWidget
{
	GENERATED_BODY()

public:
	void Init(EPopRowKind InKind, FName InId, const FText& InLabel, float InMin = 0.f, float InMax = 1.f);
	void Refresh();

	EPopRowKind Kind = EPopRowKind::Button;
	FName Id;
	float Min = 0.f, Max = 1.f;
	TWeakObjectPtr<class UPopControlsMenu> Menu;

protected:
	virtual void NativeOnInitialized() override;

private:
	UFUNCTION() void OnKeySelected(FInputChord Chord);
	UFUNCTION() void OnSlider(float Value);
	UFUNCTION() void OnToggle(bool bChecked);
	UFUNCTION() void OnClicked();

	UPROPERTY() TObjectPtr<UTextBlock> Label;
	UPROPERTY() TObjectPtr<UTextBlock> Value;
	UPROPERTY() TObjectPtr<UInputKeySelector> KeySelector;
	UPROPERTY() TObjectPtr<USlider> Slider;
	UPROPERTY() TObjectPtr<class UCheckBox> Check;
	UPROPERTY() TObjectPtr<class UButton> Button;
	FText LabelText;
};

UCLASS()
class POPUNREAL_API UPopControlsMenu : public UUserWidget
{
	GENERATED_BODY()

public:
	/** Open/close for the owning player: pauses the game, switches input to the menu. */
	static void Toggle(APlayerController* PC);

	float GetValue(FName Id) const;
	void SetValue(FName Id, float V);
	void OnButton(FName Id);
	void Rebuild();

protected:
	virtual void NativeOnInitialized() override;
	virtual FReply NativeOnKeyDown(const FGeometry& Geometry, const FKeyEvent& KeyEvent) override;

private:
	UPopSettingRow* AddRow(EPopRowKind Kind, FName Id, const FString& Label, float Min = 0.f, float Max = 1.f);
	void AddHeader(const FString& Text);
	void Close();

	UPROPERTY() TObjectPtr<UVerticalBox> List;
	UPROPERTY() TArray<TObjectPtr<UPopSettingRow>> Rows;
};
