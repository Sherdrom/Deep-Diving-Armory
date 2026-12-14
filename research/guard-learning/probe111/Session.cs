using System;
using System.Linq;
using System.Text.Json;

// Shared by the offline wire fixture and the managed Probe. No caller-supplied action.
sealed class Session111
{
    public const string Model = "845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6";
    public const string State = "46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9";
    readonly DecisionPort decisions;
    public long Cursor { get; private set; }

    public Session111(byte[] policy, byte[] checkpoint, byte[] original, string game)
    {
        Residual.Check(Residual.Hash(checkpoint)==State,"state digest");
        using var doc=JsonDocument.Parse(checkpoint);
        var cp=doc.RootElement;
        Cursor=cp.GetProperty("cursor").GetInt64();
        Residual.Check(cp.GetProperty("policy").GetString()==Model && cp.GetProperty("step").GetInt32()==8 &&
            cp.GetProperty("seed").GetInt32()==110 && Cursor==160,"cursor binding");
        decisions=new DecisionPort(new Residual(policy,Model),original,game);
    }

    public DecisionPort.Receipt Choose(string wire,string seat,int seq,int frame,int origin,int[] legal)
    {
        var receipt=decisions.Choose(wire,seat,seq,frame,origin,legal,
            Enumerable.Repeat(true,legal.Length).ToArray(),Cursor);
        Residual.Check(receipt.counter==Cursor && receipt.policy==Model,"decision receipt");
        Cursor++;
        return receipt;
    }
}
