// R93, common to both builds. The only side input is a single opening registration.
using System.Text.Json;
namespace DDA.EnemyAI;

internal static partial class PatrolBridge
{
    private static int ordinal;
    private static readonly int[] chooseCalls=new int[2];
    private static string layoutKey="", openingKey="";
    private static void Register()
    {
        ordinal=chooseCalls[0]=chooseCalls[1]=0;
        if (episode.Length==0 || episode.Any(c=>!char.IsAsciiLetterOrDigit(c) && c!='-' && c!='_'))
            throw new InvalidOperationException("unsafe episode key");
        using var doc=JsonDocument.Parse(System.IO.File.ReadAllBytes(
            System.IO.Path.Combine(root,episode+".registration")));
        var item=doc.RootElement;
        if (item.EnumerateObject().Count()!=3 || item.GetProperty("game").GetString()!=episode)
            throw new InvalidOperationException("unbound opening");
        layoutKey=item.GetProperty("geometry").GetString()!;
        openingKey=item.GetProperty("opening").GetString()!;
    }
    private static void Mirror<T>(string channel,T data) =>
        System.IO.File.AppendAllText(System.IO.Path.Combine(root,"runtime.jsonl"),
            JsonSerializer.Serialize(new {episode,ordinal=++ordinal,frame,channel,data},json)+"\n");
    private static string Who(Character c) => c==recipient ? "h0" : "h1";
    internal static void EnterChoose(Character c)
    {
        if (!seats.ContainsKey(c)) return;
        LiveIntent.Enter(c,seats[c]);
        Mirror("enter",new {seat=Who(c),call=++chooseCalls[c==recipient?0:1],origin=c.CurrentHull?.ID ?? 0});
    }
    internal static void ExitChoose(Character c,Hull? result)
    {
        if (!seats.ContainsKey(c)) return;
        Mirror("return",new {seat=Who(c),call=chooseCalls[c==recipient?0:1],target=result?.ID});
        LiveIntent.Complete(c,seats[c],result?.ID);
    }
    private static ActionResult? Seen(Character c,ActionResult? previous)
    {
        Mirror("before",new {seat=Who(c),previous});
        LiveIntent.GraphReceipt(c,previous);
        return previous;
    }
    private static void Opened(Character c,ActionExecutor ex,int origin,int[]? legal)
    {
        Mirror("execution",new {seat=Who(c),seq=ex.Active,origin,goal=ex.Target,legal});
        LiveIntent.Opened(c,ex,legal);
    }

    private static bool DispatchRecorded(Character c,ActionExecutor ex,int id,int goal,System.Action native)
    {
        var scope=new {seat=Who(c),seq=id,goal};
        bool sent=ex.Dispatch(frame,id,goal,()=>{
            Mirror("callback",scope);
            native();
            Mirror("callback_return",scope);
        });
        Mirror(sent?"seek_return":"seek_rejected",scope);
        LiveIntent.Dispatched(c,id,goal,sent);
        if (sent) LiveIntent.PointSent(c,id,goal);
        LiveIntent.GraphSeek(c,id,goal,false,sent);
        if (sent) LiveIntent.LadderOpportunity(c,id,goal);
        return sent;
    }
}
