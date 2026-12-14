// Only loaded into the small BCL fixture. No game references.
namespace Twin;
public static class Cache {
    public static object Root;
    public static object Weak;
    public static object Other;
    public static int Starts;
}
public static class Dormant {
    public static object Value;
    static Dormant() { Cache.Starts++; Value=new object(); }
}
#if OTHER_BUILD
public sealed class OtherBuild {}
#endif
