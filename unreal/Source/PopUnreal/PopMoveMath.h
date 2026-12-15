// Analog movement math (docs/input-and-movement.md): pure functions, no engine state.
#pragma once

#include "CoreMinimal.h"

namespace PopMoveMath
{
	/** Radial scaled dead zone: 0 below Inner, rescaled to 0..1 between Inner and Outer, 1 above Outer. Direction kept. */
	inline FVector2D RadialDeadZone(const FVector2D& In, float Inner, float Outer)
	{
		const float Len = In.Size();
		if (Len <= Inner || Len < KINDA_SMALL_NUMBER)
		{
			return FVector2D::ZeroVector;
		}
		const float Scaled = FMath::Clamp((Len - Inner) / FMath::Max(Outer - Inner, KINDA_SMALL_NUMBER), 0.f, 1.f);
		return In / Len * Scaled;
	}

	/** Stick magnitude (0..1, after the dead zone) -> speed fraction: response exponent, plateau near full deflection
	 *  so running is easy to hold. */
	inline float SpeedFraction(float Magnitude, float Exponent, float Plateau)
	{
		const float M = FMath::Clamp(Magnitude / FMath::Max(Plateau, KINDA_SMALL_NUMBER), 0.f, 1.f);
		return FMath::Pow(M, FMath::Max(Exponent, 0.1f));
	}
}
