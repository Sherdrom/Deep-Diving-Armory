#if CLIENT
using Microsoft.Xna.Framework.Graphics;

namespace DLCMobileBase;

[HarmonyPatch(typeof(GUI), nameof(GUI.Draw), new Type[] { typeof(Camera), typeof(SpriteBatch) })]
internal static class DLCMobileBaseGuiPatch
{
    private static void Postfix(SpriteBatch spriteBatch) => DLCMobileBaseClient.Draw(spriteBatch);
}
#endif
