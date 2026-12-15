using UnrealBuildTool;

public class PopUnrealTarget : TargetRules
{
	public PopUnrealTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("PopUnreal");
	}
}
