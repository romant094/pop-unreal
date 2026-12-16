#include "PopSave.h"

#include "Kismet/GameplayStatics.h"
#include "PopCharacter.h"
#include "PopGameInstance.h"
#include "PopRewind.h"

namespace
{
	FString MapPath(const UObject* W) { return TEXT("/Game/Maps/") + UGameplayStatics::GetCurrentLevelName(W); }

	void Fill(UPopGameInstance* GI, const FTransform& T, const FRotator& R, float Health, int32 Sand)
	{
		GI->bHasPendingTransform = true;
		GI->PendingTransform = T;
		GI->PendingControlRotation = R;
		GI->Health = Health;
		GI->SandTanks = Sand;
	}
}

void PopSave::SetRespawn(APopCharacter* P)
{
	if (UPopGameInstance* GI = Cast<UPopGameInstance>(P->GetGameInstance()))
	{
		GI->bHasRespawn = true;
		GI->RespawnMap = MapPath(P);
		GI->RespawnTransform = P->GetActorTransform();
		GI->RespawnControlRotation = P->GetControlRotation();
	}
}

void PopSave::Save(APopCharacter* P)
{
	UPopSaveGame* S = Cast<UPopSaveGame>(UGameplayStatics::CreateSaveGameObject(UPopSaveGame::StaticClass()));
	S->Map = MapPath(P);
	S->Transform = P->GetActorTransform();
	S->ControlRotation = P->GetControlRotation();
	S->Health = P->Health;
	if (const UPopRewindSubsystem* RS = P->GetWorld()->GetSubsystem<UPopRewindSubsystem>()) S->SandTanks = RS->SandTanks;
	const bool bOk = UGameplayStatics::SaveGameToSlot(S, UPopSaveGame::Slot, 0);
	UE_LOG(LogTemp, Display, TEXT("PopSave saved %s at %s (%s)"), *S->Map, *S->Transform.GetLocation().ToCompactString(), bOk ? TEXT("ok") : TEXT("failed"));
	SetRespawn(P);
}

void PopSave::Respawn(APopCharacter* P)
{
	UPopGameInstance* GI = Cast<UPopGameInstance>(P->GetGameInstance());
	FString Map = MapPath(P);
	if (GI && GI->bHasRespawn)
	{
		Map = GI->RespawnMap;
		Fill(GI, GI->RespawnTransform, GI->RespawnControlRotation, P->MaxHealth, -1);
		UE_LOG(LogTemp, Display, TEXT("PopSave respawn at %s %s"), *Map, *GI->RespawnTransform.GetLocation().ToCompactString());
	}
	UGameplayStatics::OpenLevel(P, FName(*Map));
}

bool PopSave::Continue(APopCharacter* P)
{
	UPopGameInstance* GI = Cast<UPopGameInstance>(P->GetGameInstance());
	if (!GI || GI->bContinued || !FParse::Param(FCommandLine::Get(), TEXT("PopContinue")))
	{
		return false;
	}
	GI->bContinued = true;
	const UPopSaveGame* S = Cast<UPopSaveGame>(UGameplayStatics::LoadGameFromSlot(UPopSaveGame::Slot, 0));
	if (!S)
	{
		return false;
	}
	UE_LOG(LogTemp, Display, TEXT("PopSave continue %s at %s"), *S->Map, *S->Transform.GetLocation().ToCompactString());
	Fill(GI, S->Transform, S->ControlRotation, S->Health, S->SandTanks);
	GI->bHasRespawn = true;
	GI->RespawnMap = S->Map;
	GI->RespawnTransform = S->Transform;
	GI->RespawnControlRotation = S->ControlRotation;
	if (S->Map != MapPath(P))
	{
		UGameplayStatics::OpenLevel(P, FName(*S->Map));
		return true;
	}
	return false; // same map: BeginPlay picks the pending transform up
}
