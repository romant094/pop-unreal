#include "PopControlsMenu.h"

#include "Blueprint/WidgetTree.h"
#include "Components/Border.h"
#include "Components/Button.h"
#include "Components/CheckBox.h"
#include "Components/HorizontalBox.h"
#include "Components/HorizontalBoxSlot.h"
#include "Components/InputKeySelector.h"
#include "Components/ScrollBox.h"
#include "Components/SizeBox.h"
#include "Components/Slider.h"
#include "Components/TextBlock.h"
#include "Components/VerticalBox.h"
#include "Components/VerticalBoxSlot.h"
#include "Engine/LocalPlayer.h"
#include "Framework/Application/SlateApplication.h"
#include "Styling/CoreStyle.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/GameplayStatics.h"
#include "PopCharacter.h"
#include "PopControlSettings.h"

namespace
{
	FText Num2(float V)
	{
		FNumberFormattingOptions O;
		O.MaximumFractionalDigits = 2;
		O.UseGrouping = false;
		return FText::AsNumber(V, &O);
	}

	ULocalPlayer* OwnerLP(const UUserWidget* W)
	{
		const APlayerController* PC = W ? W->GetOwningPlayer() : nullptr;
		return PC ? PC->GetLocalPlayer() : nullptr;
	}

	// rebindable actions: (mapping base name, label); each gets a gamepad and a keyboard row
	struct FActionRow { const TCHAR* Action; const TCHAR* Label; bool bPad; bool bKbm; };
	const FActionRow ActionRows[] = {
		{TEXT("Move"), TEXT("Move"), true, false}, {TEXT("LookStick"), TEXT("Camera"), true, false},
		{TEXT("Jump"), TEXT("Jump / wall run"), true, true}, {TEXT("Attack"), TEXT("Attack"), true, true},
		{TEXT("Roll"), TEXT("Roll / dodge"), true, true}, {TEXT("Vault"), TEXT("Vault / dagger power"), true, true},
		{TEXT("Rewind"), TEXT("Rewind"), true, true}, {TEXT("Block"), TEXT("Block"), true, true},
		{TEXT("SlowMotion"), TEXT("Slow motion"), true, true}, {TEXT("CenterCamera"), TEXT("Center camera"), true, true},
		{TEXT("FirstPerson"), TEXT("First-person look"), true, true}, {TEXT("Map"), TEXT("Map"), true, true},
		{TEXT("Pause"), TEXT("Pause"), true, true}, {TEXT("Walk"), TEXT("Walk (hold)"), false, true}};
}

// ---------------------------------------------------------------- row

void UPopSettingRow::Init(EPopRowKind InKind, FName InId, const FText& InLabel, float InMin, float InMax)
{
	Kind = InKind; Id = InId; LabelText = InLabel; Min = InMin; Max = InMax;
}

void UPopSettingRow::NativeOnInitialized()
{
	Super::NativeOnInitialized();
	UHorizontalBox* Box = WidgetTree->ConstructWidget<UHorizontalBox>();
	WidgetTree->RootWidget = Box;
	Label = WidgetTree->ConstructWidget<UTextBlock>();
	Label->SetMinDesiredWidth(360.f);
	Box->AddChildToHorizontalBox(Label)->SetVerticalAlignment(VAlign_Center);
	Value = WidgetTree->ConstructWidget<UTextBlock>();
	Value->SetMinDesiredWidth(140.f);
}

void UPopSettingRow::Refresh()
{
	UHorizontalBox* Box = Cast<UHorizontalBox>(WidgetTree->RootWidget);
	if (!Box)
	{
		return;
	}
	Label->SetText(LabelText);
	UPopControlsMenu* M = Menu.Get();
	switch (Kind)
	{
	case EPopRowKind::Key:
		if (!KeySelector)
		{
			KeySelector = WidgetTree->ConstructWidget<UInputKeySelector>();
			KeySelector->SetAllowGamepadKeys(Id.ToString().EndsWith(TEXT("_Pad")));
			KeySelector->SetEscapeKeys({EKeys::Escape, EKeys::Gamepad_Special_Right});
			KeySelector->OnKeySelected.AddDynamic(this, &UPopSettingRow::OnKeySelected);
			FTextBlockStyle TS = FTextBlockStyle::GetDefault();
			TS.SetColorAndOpacity(FSlateColor(FLinearColor(0.05f, 0.05f, 0.05f)));
			TS.SetFont(FCoreStyle::GetDefaultFontStyle("Regular", 10));
			KeySelector->SetTextStyle(TS);
			Box->AddChildToHorizontalBox(KeySelector)->SetPadding(FMargin(8.f, 2.f));
			Box->AddChildToHorizontalBox(Value)->SetVerticalAlignment(VAlign_Center);
		}
		{
			const FKey K = PopInputRemap::CurrentKey(OwnerLP(this), Id);
			KeySelector->SetSelectedKey(FInputChord(K));
			Value->SetText(PopInputRemap::KeyLabel(K, UPopControlSettings::Get()->GlyphStyle));
		}
		break;
	case EPopRowKind::Slider:
		if (!Slider)
		{
			Slider = WidgetTree->ConstructWidget<USlider>();
			Slider->SetMinValue(Min);
			Slider->SetMaxValue(Max);
			Slider->SetStepSize((Max - Min) / 40.f);
			Slider->OnValueChanged.AddDynamic(this, &UPopSettingRow::OnSlider);
			USizeBox* Size = WidgetTree->ConstructWidget<USizeBox>();
			Size->SetWidthOverride(300.f);
			Size->AddChild(Slider);
			Box->AddChildToHorizontalBox(Size)->SetPadding(FMargin(8.f, 2.f));
			Box->AddChildToHorizontalBox(Value)->SetVerticalAlignment(VAlign_Center);
		}
		if (M)
		{
			const float V = M->GetValue(Id);
			Slider->SetValue(V);
			Value->SetText(Num2(V));
		}
		break;
	case EPopRowKind::Toggle:
		if (!Check)
		{
			Check = WidgetTree->ConstructWidget<UCheckBox>();
			Check->OnCheckStateChanged.AddDynamic(this, &UPopSettingRow::OnToggle);
			Box->AddChildToHorizontalBox(Check)->SetPadding(FMargin(8.f, 2.f));
		}
		if (M)
		{
			Check->SetIsChecked(M->GetValue(Id) > 0.5f);
		}
		break;
	case EPopRowKind::Button:
		if (!Button)
		{
			Button = WidgetTree->ConstructWidget<UButton>();
			UTextBlock* T = WidgetTree->ConstructWidget<UTextBlock>();
			T->SetText(LabelText);
			Button->AddChild(T);
			Button->OnClicked.AddDynamic(this, &UPopSettingRow::OnClicked);
			Label->SetText(FText::GetEmpty());
			Label->SetMinDesiredWidth(0.f);
			Box->AddChildToHorizontalBox(Button)->SetPadding(FMargin(0.f, 4.f));
		}
		break;
	}
}

void UPopSettingRow::OnKeySelected(FInputChord Chord)
{
	if (PopInputRemap::Rebind(OwnerLP(this), Id, Chord.Key))
	{
		UPopControlSettings::Get()->Preset = EPopLayoutPreset::Custom;
		UPopControlSettings::Get()->Save();
	}
	if (UPopControlsMenu* M = Menu.Get()) M->Rebuild();
}

void UPopSettingRow::OnSlider(float V)
{
	if (UPopControlsMenu* M = Menu.Get()) M->SetValue(Id, V);
	Value->SetText(Num2(V));
}

void UPopSettingRow::OnToggle(bool bChecked)
{
	if (UPopControlsMenu* M = Menu.Get()) M->SetValue(Id, bChecked ? 1.f : 0.f);
}

void UPopSettingRow::OnClicked()
{
	if (UPopControlsMenu* M = Menu.Get()) M->OnButton(Id);
}

// ---------------------------------------------------------------- menu

void UPopControlsMenu::Toggle(APlayerController* PC)
{
	if (!PC)
	{
		return;
	}
	for (TObjectIterator<UPopControlsMenu> It; It; ++It)
	{
		if (It->GetOwningPlayer() == PC && It->IsInViewport())
		{
			It->Close();
			return;
		}
	}
	UPopControlsMenu* W = CreateWidget<UPopControlsMenu>(PC, UPopControlsMenu::StaticClass());
	W->AddToViewport(100);
	PC->SetPause(true);
	PC->SetShowMouseCursor(true);
	FInputModeUIOnly Mode;
	Mode.SetWidgetToFocus(W->TakeWidget());
	PC->SetInputMode(Mode);
	W->SetKeyboardFocus();
	if (W->Rows.Num() > 0)
	{
		W->Rows[0]->SetFocus(); // gamepad navigation starts on the first row
	}
}

void UPopControlsMenu::Close()
{
	UPopControlSettings::Get()->Save();
	if (APlayerController* PC = GetOwningPlayer())
	{
		PC->SetPause(false);
		PC->SetShowMouseCursor(false);
		PC->SetInputMode(FInputModeGameOnly());
		if (APopCharacter* C = Cast<APopCharacter>(PC->GetPawn()))
		{
			C->ApplyControlSettings();
		}
	}
	RemoveFromParent();
}

FReply UPopControlsMenu::NativeOnKeyDown(const FGeometry& Geometry, const FKeyEvent& KeyEvent)
{
	const FKey K = KeyEvent.GetKey();
	if (K == EKeys::Escape || K == EKeys::Gamepad_Special_Right || K == EKeys::Gamepad_FaceButton_Right)
	{
		Close();
		return FReply::Handled();
	}
	return Super::NativeOnKeyDown(Geometry, KeyEvent);
}

void UPopControlsMenu::NativeOnInitialized()
{
	Super::NativeOnInitialized();
	SetIsFocusable(true);
	UBorder* Back = WidgetTree->ConstructWidget<UBorder>();
	Back->SetBrushColor(FLinearColor(0.f, 0.f, 0.f, 0.82f));
	Back->SetPadding(FMargin(80.f, 40.f));
	WidgetTree->RootWidget = Back;
	UScrollBox* Scroll = WidgetTree->ConstructWidget<UScrollBox>();
	Back->SetContent(Scroll);
	List = WidgetTree->ConstructWidget<UVerticalBox>();
	Scroll->AddChild(List);
	Rebuild();
}

void UPopControlsMenu::AddHeader(const FString& Text)
{
	UTextBlock* T = WidgetTree->ConstructWidget<UTextBlock>();
	T->SetText(FText::FromString(Text));
	FSlateFontInfo F = T->GetFont();
	F.Size = 22;
	T->SetFont(F);
	List->AddChildToVerticalBox(T)->SetPadding(FMargin(0.f, 18.f, 0.f, 6.f));
}

UPopSettingRow* UPopControlsMenu::AddRow(EPopRowKind Kind, FName Id, const FString& Label, float Min, float Max)
{
	UPopSettingRow* R = CreateWidget<UPopSettingRow>(this, UPopSettingRow::StaticClass());
	R->Init(Kind, Id, FText::FromString(Label), Min, Max);
	R->Menu = this;
	R->Refresh();
	List->AddChildToVerticalBox(R)->SetPadding(FMargin(0.f, 2.f));
	Rows.Add(R);
	return R;
}

void UPopControlsMenu::Rebuild()
{
	List->ClearChildren();
	Rows.Reset();
	const UPopControlSettings* S = UPopControlSettings::Get();
	static const TCHAR* PresetNames[] = {TEXT("Default"), TEXT("Classic PoP"), TEXT("Left-handed"), TEXT("Custom")};
	AddHeader(FString::Printf(TEXT("CONTROLS  -  layout: %s"), PresetNames[(int32)S->Preset]));
	AddRow(EPopRowKind::Button, "Resume", TEXT("Resume"));
	AddRow(EPopRowKind::Button, "PresetDefault", TEXT("Layout: Default"));
	AddRow(EPopRowKind::Button, "PresetClassic", TEXT("Layout: Classic PoP"));
	AddRow(EPopRowKind::Button, "PresetLeft", TEXT("Layout: Left-handed (sticks swapped)"));
	AddRow(EPopRowKind::Button, "Glyphs", FString::Printf(TEXT("Button labels: %s"),
		S->GlyphStyle == EPopGlyphStyle::Xbox ? TEXT("Xbox") : TEXT("PlayStation")));

	AddHeader(TEXT("Gamepad"));
	for (const FActionRow& A : ActionRows)
	{
		if (A.bPad) AddRow(EPopRowKind::Key, *FString::Printf(TEXT("%s_Pad"), A.Action), A.Label);
	}
	AddHeader(TEXT("Keyboard / mouse"));
	for (const FActionRow& A : ActionRows)
	{
		if (A.bKbm) AddRow(EPopRowKind::Key, *FString::Printf(TEXT("%s_KBM"), A.Action), A.Label);
	}
	AddRow(EPopRowKind::Key, "Move_KBM_Up", TEXT("Move forward"));
	AddRow(EPopRowKind::Key, "Move_KBM_Down", TEXT("Move back"));
	AddRow(EPopRowKind::Key, "Move_KBM_Left", TEXT("Move left"));
	AddRow(EPopRowKind::Key, "Move_KBM_Right", TEXT("Move right"));

	AddHeader(TEXT("Sticks and camera"));
	AddRow(EPopRowKind::Slider, "MoveDeadZone", TEXT("Left stick dead zone"), 0.f, 0.4f);
	AddRow(EPopRowKind::Slider, "MoveCurve", TEXT("Left stick response curve"), 1.f, 2.f);
	AddRow(EPopRowKind::Slider, "LookDeadZone", TEXT("Right stick dead zone"), 0.f, 0.4f);
	AddRow(EPopRowKind::Slider, "LookCurve", TEXT("Right stick response curve"), 1.f, 2.5f);
	AddRow(EPopRowKind::Slider, "StickSens", TEXT("Camera speed (stick)"), 0.5f, 2.f);
	AddRow(EPopRowKind::Slider, "MouseSens", TEXT("Mouse sensitivity"), 0.25f, 3.f);
	AddRow(EPopRowKind::Toggle, "InvertX", TEXT("Invert camera X"));
	AddRow(EPopRowKind::Toggle, "InvertY", TEXT("Invert camera Y"));
	AddRow(EPopRowKind::Toggle, "ToggleHolds", TEXT("Toggle instead of hold (walk, rewind, block)"));
	AddRow(EPopRowKind::Toggle, "Vibration", TEXT("Vibration"));
	AddRow(EPopRowKind::Slider, "VibrationStrength", TEXT("Vibration strength"), 0.f, 1.f);
	AddRow(EPopRowKind::Button, "ResetAll", TEXT("Reset all controls to defaults"));
}

float UPopControlsMenu::GetValue(FName Id) const
{
	const UPopControlSettings* S = UPopControlSettings::Get();
	if (Id == "MoveDeadZone") return S->MoveDeadZoneInner;
	if (Id == "MoveCurve") return S->MoveResponseExponent;
	if (Id == "LookDeadZone") return S->LookDeadZoneInner;
	if (Id == "LookCurve") return S->LookExponent;
	if (Id == "StickSens") return S->StickSensitivity;
	if (Id == "MouseSens") return S->MouseSensitivity;
	if (Id == "InvertX") return S->bInvertX;
	if (Id == "InvertY") return S->bInvertY;
	if (Id == "ToggleHolds") return S->bToggleHolds;
	if (Id == "Vibration") return S->bVibration;
	if (Id == "VibrationStrength") return S->VibrationStrength;
	return 0.f;
}

void UPopControlsMenu::SetValue(FName Id, float V)
{
	UPopControlSettings* S = UPopControlSettings::Get();
	if (Id == "MoveDeadZone") S->MoveDeadZoneInner = V;
	else if (Id == "MoveCurve") S->MoveResponseExponent = V;
	else if (Id == "LookDeadZone") S->LookDeadZoneInner = V;
	else if (Id == "LookCurve") S->LookExponent = V;
	else if (Id == "StickSens") S->StickSensitivity = V;
	else if (Id == "MouseSens") S->MouseSensitivity = V;
	else if (Id == "InvertX") S->bInvertX = V > 0.5f;
	else if (Id == "InvertY") S->bInvertY = V > 0.5f;
	else if (Id == "ToggleHolds") S->bToggleHolds = V > 0.5f;
	else if (Id == "Vibration") S->bVibration = V > 0.5f;
	else if (Id == "VibrationStrength") S->VibrationStrength = V;
	S->Save();
	if (APlayerController* PC = GetOwningPlayer())
	{
		if (APopCharacter* C = Cast<APopCharacter>(PC->GetPawn()))
		{
			C->ApplyControlSettings();
		}
	}
}

void UPopControlsMenu::OnButton(FName Id)
{
	ULocalPlayer* LP = OwnerLP(this);
	UPopControlSettings* S = UPopControlSettings::Get();
	if (Id == "Resume") { Close(); return; }
	if (Id == "PresetDefault") PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::Default);
	else if (Id == "PresetClassic") PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::ClassicPoP);
	else if (Id == "PresetLeft") PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::LeftHanded);
	else if (Id == "Glyphs") S->GlyphStyle = S->GlyphStyle == EPopGlyphStyle::Xbox ? EPopGlyphStyle::PlayStation : EPopGlyphStyle::Xbox;
	else if (Id == "ResetAll") { S->ResetToDefaults(); PopInputRemap::ApplyPreset(LP, EPopLayoutPreset::Default); }
	S->Save();
	Rebuild();
	if (Rows.Num() > 0) Rows[0]->SetFocus();
}
