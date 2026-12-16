// Tutorial hints (Phase 3.6): the level's Tutorial objects (AI model Tutorial, e.g. 0101_Entree_TUT_VertWalling) mark
// where the original teaches a move; the topic comes from the object name. The original texts are picked by AI
// scripts, so the hints are written for this port and name the player's current buttons ({Action} -> pad / keys).
#pragma once

#include "CoreMinimal.h"
#include "Engine/LocalPlayer.h"
#include "PopControlSettings.h"

namespace PopTutorial
{
	struct FHint { const TCHAR* Prefix; const TCHAR* Text; };
	inline const FHint Hints[] = {
		{TEXT("VertWalling"), TEXT("Run at a wall and press {Jump} to run up it, then grab the ledge at the top.")},
		{TEXT("HorWalling"), TEXT("Run alongside a wall and press {Jump} to run along it.")},
		{TEXT("WallingRebound"), TEXT("During a wall run press {Jump} to leap off the wall.")},
		{TEXT("RepeatRebound"), TEXT("During a wall run press {Jump} to leap off the wall.")},
		{TEXT("RunJump"), TEXT("Run and press {Jump} to jump across gaps.")},
		{TEXT("BasLedge"), TEXT("Jump to grab a ledge. Move to shimmy, {Jump} climbs up, {Roll} lets go.")},
		{TEXT("AdvLedge"), TEXT("Hanging from a ledge: move to shimmy, {Jump} climbs up, {Roll} drops.")},
		{TEXT("LedgeEject"), TEXT("Hanging from a ledge: pull back and press {Jump} to jump away from the wall.")},
		{TEXT("Bar"), TEXT("Jump to catch a bar. {Jump} swings you off it, {Roll} drops.")},
		{TEXT("Column"), TEXT("Jump onto a column. Up / down climbs and slides, left / right turns around it, {Jump} leaps off.")},
		{TEXT("AdvColumn"), TEXT("On a column, aim with the stick and press {Jump} to leap in that direction.")},
		{TEXT("Ladder"), TEXT("Walk into a ladder to climb it; keep pushing up at the top to climb out. {Jump} jumps off.")},
		{TEXT("Rope"), TEXT("Jump onto a rope: the jump keeps you swinging. Up / down climbs, {Jump} lets go.")},
		{TEXT("Beam"), TEXT("Narrow beams: the Prince slows down to keep his balance.")},
		{TEXT("BasFighting"), TEXT("{Attack} attacks, {Block} blocks. Knock a sand creature down, then press {Vault} to stab it with the Dagger.")},
		{TEXT("AdvFighting"), TEXT("Sand creatures rise again unless you stab them with the Dagger ({Vault}) while they are down.")},
		{TEXT("Dagger"), TEXT("Stab a fallen sand creature with {Vault} to absorb its sand.")},
		{TEXT("Retrieve"), TEXT("Stab a fallen sand creature with {Vault} to absorb its sand.")},
		{TEXT("CounterRetrieve"), TEXT("Stab a fallen sand creature with {Vault} to absorb its sand.")},
		{TEXT("FreezeSlice"), TEXT("Press {Vault} next to a standing sand creature to freeze it (one sand tank), then shatter it with {Attack}.")},
		{TEXT("Freeze"), TEXT("Press {Vault} next to a standing sand creature to freeze it (one sand tank), then shatter it with {Attack}.")},
		{TEXT("BlockDodge"), TEXT("Hold {Block} to block attacks from the front.")},
		{TEXT("AdvRewind"), TEXT("Hold {Rewind} to turn back time. Each rewind uses one sand tank.")},
		{TEXT("SandInterface"), TEXT("Sand tanks (top left) power the Dagger. Hold {Rewind} to turn back time.")},
		{TEXT("PowerTankCreation"), TEXT("Absorbing sand fills your sand tanks.")},
		{TEXT("SandCloud"), TEXT("Press {Vault} at a sand cloud to absorb it and refill your sand tanks.")},
		{TEXT("Water"), TEXT("Press {Vault} at a fountain to drink and restore your health.")},
		{TEXT("Camera"), TEXT("Move the camera with the right stick or the mouse.")},
		{TEXT("PrinceAndCamera"), TEXT("Move with the left stick; the right stick moves the camera.")},
		{TEXT("PushPull"), TEXT("Hold {Block} next to a block to grab it, then push or pull with the stick.")},
		{TEXT("SmashObject"), TEXT("Break objects with {Attack}.")},
		{TEXT("Spikes"), TEXT("Spikes and blades hurt: time your moves.")},
		{TEXT("SpikyPoles"), TEXT("Spikes and blades hurt: time your moves.")},
	};

	/** Hint text for a topic with {Action} replaced by "pad button / key", or empty if the topic has no hint. */
	inline FText Text(const FString& Topic, ULocalPlayer* LP)
	{
		for (const FHint& H : Hints)
		{
			if (!Topic.StartsWith(H.Prefix))
			{
				continue;
			}
			FString S = H.Text;
			const EPopGlyphStyle Style = UPopControlSettings::Get()->GlyphStyle;
			for (const TCHAR* A : {TEXT("Jump"), TEXT("Roll"), TEXT("Attack"), TEXT("Block"), TEXT("Vault"), TEXT("Rewind")})
			{
				const FString Tok = FString::Printf(TEXT("{%s}"), A);
				if (!S.Contains(Tok)) continue;
				if (!LP) { S = S.Replace(*Tok, A); continue; }
				const FString Pad = PopInputRemap::KeyLabel(PopInputRemap::CurrentKey(LP, FName(FString(A) + TEXT("_Pad"))), Style).ToString();
				const FString Kbm = PopInputRemap::KeyLabel(PopInputRemap::CurrentKey(LP, FName(FString(A) + TEXT("_KBM"))), Style).ToString();
				S = S.Replace(*Tok, *FString::Printf(TEXT("%s / %s"), *Pad, *Kbm));
			}
			return FText::FromString(S);
		}
		return FText::GetEmpty();
	}
}
