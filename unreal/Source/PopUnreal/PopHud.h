// Minimal HUD: health bar and sand tanks (built in C++).
#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "PopHud.generated.h"

UCLASS()
class POPUNREAL_API UPopHud : public UUserWidget
{
	GENERATED_BODY()

public:
	/** Tutorial hint at the bottom of the screen for a few seconds. */
	void ShowHint(const FText& Text, float Seconds = 7.f);

protected:
	virtual void NativeOnInitialized() override;
	virtual void NativeTick(const FGeometry& Geometry, float Dt) override;

private:
	UPROPERTY() TObjectPtr<class UProgressBar> HealthBar;
	UPROPERTY() TObjectPtr<class UTextBlock> SandText;
	UPROPERTY() TObjectPtr<class UTextBlock> HintText;
	float HintTime = 0.f;
};
