// Inserted only into the BCL fixture. The navigation delegate observes the actual Goal getter.
if (layout.StartsWith("pt_"))
{
    var c=actors[0];
    var route=routes[0];
    if(tick==1)
    {
        Choose(0);
        if(layout=="pt_duo") Choose(1);
        bool legacy=layout is "pt_shadow" or "pt_off" or "pt_empty" or "pt_cap" or "pt_disconnected";
        var expected=legacy ? points[1] : sidePoint;
        Check(route.Goal==expected.WorldPosition,layout+" first point "+route.Goal);
        var before=route.Goal;
        sub.Shift=new Vector2(230,-301);
        Check(route.Goal==before+sub.Shift,"point stuck in world");
    }
    if(tick==2)
    {
        if (layout=="pt_invalid") sidePoint.IsDisabled=true;
        if (layout=="pt_yield") PatrolBridge.Yield(c,"safety");
        if (layout=="pt_death") { c.IsDead=true; PatrolBridge.Observe(c); }
        if (layout=="pt_removed") sidePoint.Removed=true;
        if (layout=="pt_detach") sidePoint.linkedTo.Clear();
        if(layout is "pt_invalid" or "pt_yield" or "pt_death" or "pt_removed" or "pt_detach")
            Check(route.Goal==points[1].WorldPosition,"unsafe hold");
        if(layout is "pt_arrive" or "pt_timeout" or "pt_left")
        {
            c.CurrentHull=rooms[1];
            Choose(0);
            Check(route.Goal==sidePoint.WorldPosition,"lost final leg");
        }
        if(layout=="pt_duo")
        {
            PatrolBridge.Yield(c,"safety");
            Check(route.Goal==points[1].WorldPosition && routes[1].Goal==sidePoint.WorldPosition,"shared lease");
        }
        if(layout=="pt_cache") Choose(0);
    }
    if (tick==3 && layout=="pt_left") c.CurrentHull=rooms[0];
    if (tick==3 && layout=="pt_arrive") c.Offset=new(-130,0); // boundary is inclusive
    if (tick==4 && layout is "pt_arrive" or "pt_left") Check(!PatrolBridge.FinishInside(c,rooms[1]),"stuck");
    if (tick==121 && layout=="pt_timeout") Check(PatrolBridge.FinishInside(c,rooms[1]),"early timeout");
    if (tick==123 && layout=="pt_timeout") Check(!PatrolBridge.FinishInside(c,rooms[1]),"missing timeout");
}
