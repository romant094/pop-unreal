#include "PopHud.h"

#include "Blueprint/WidgetTree.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/ProgressBar.h"
#include "Components/TextBlock.h"
#include "Components/VerticalBox.h"
#include "Engine/World.h"
#include "PopCharacter.h"
#include "PopRewind.h"

void UPopHud::NativeOnInitialized()
{
	Super::NativeOnInitialized();
	UCanvasPanel* Root = WidgetTree->ConstructWidget<UCanvasPanel>();
	WidgetTree->RootWidget = Root;
	UVerticalBox* Box = WidgetTree->ConstructWidget<UVerticalBox>();
	UCanvasPanelSlot* Slot = Root->AddChildToCanvas(Box);
	Slot->SetPosition(FVector2D(40.f, 30.f));
	Slot->SetSize(FVector2D(320.f, 60.f));
	HealthBar = WidgetTree->ConstructWidget<UProgressBar>();
	HealthBar->SetFillColorAndOpacity(FLinearColor(0.75f, 0.12f, 0.08f));
	Box->AddChildToVerticalBox(HealthBar);
	SandText = WidgetTree->ConstructWidget<UTextBlock>();
	SandText->SetColorAndOpacity(FSlateColor(FLinearColor(0.95f, 0.8f, 0.45f)));
	Box->AddChildToVerticalBox(SandText);
}

void UPopHud::NativeTick(const FGeometry& Geometry, float Dt)
{
	Super::NativeTick(Geometry, Dt);
	if (const APopCharacter* C = Cast<APopCharacter>(GetOwningPlayerPawn()))
	{
		HealthBar->SetPercent(C->Health / FMath::Max(C->MaxHealth, 1.f));
	}
	if (const UPopRewindSubsystem* S = GetWorld()->GetSubsystem<UPopRewindSubsystem>())
	{
		FString Tanks;
		for (int32 I = 0; I < S->MaxSandTanks; ++I)
		{
			Tanks += I < S->SandTanks ? TEXT("[#] ") : TEXT("[ ] ");
		}
		SandText->SetText(FText::FromString(TEXT("Sand ") + Tanks));
	}
}
