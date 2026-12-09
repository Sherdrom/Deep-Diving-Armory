using MobileBase = global::DLCMobileBase.DLCMobileBase;

namespace DLCMobileBase;

internal sealed class DLCMobileBaseAction : IStatusEffectAction
{
    public void Apply(StatusEffectParams effect)
    {
#if CLIENT
        // 单机由客户端直接执行；多人客户端等待服务端广播。
        if (GameMain.IsSingleplayer)
        {
            MobileBase.TryExecute();
        }
#else
        MobileBase.TryExecute();
#endif
    }
}
