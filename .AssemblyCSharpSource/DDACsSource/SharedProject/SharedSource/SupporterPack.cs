namespace DeepDivingArmory;

// Content moved to the supporter pack still relies on DDA's plugin features.
internal static class SupporterPack
{
    internal const string Name = "Deep-Diving-Armory-Supporter-Pack";

    internal static bool Owns(ContentPackage? package, ContentPackage? dda) =>
        package != null && (package == dda || package.Name == Name);
}
