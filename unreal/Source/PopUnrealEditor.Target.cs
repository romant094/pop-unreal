using UnrealBuildTool;

public class PopUnrealEditorTarget : TargetRules
{
	public PopUnrealEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("PopUnreal");
	}
}
