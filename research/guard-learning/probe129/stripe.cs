    // This branch exists only for two-slot transitions. The legacy prefix keeps its original clock.
    static bool Stripe(JsonElement source, JsonElement update, JsonElement cp, JsonElement prev,
                       System.Collections.Generic.HashSet<string> used) {
        if (!source.TryGetProperty("counts",out var counts))
            return N(source,"draws")>0 && checked(N(source,"start")+N(source,"draws"))==N(cp,"cursor");
        Check(counts.GetArrayLength()==2 && N(update,"updates")==1 &&
              S(update,"proof").Length==64 && S(source,"signed").Length==64, "reviewed pair");
        var games=source.GetProperty("games");
        Check(games.GetArrayLength()==2 && games.EnumerateArray().All(g=>
              g.GetString().StartsWith("fixture-",StringComparison.Ordinal)==(S(source,"kind")=="fixture")
              && used.Add(g.GetString())), "replayed job");
        long a=counts[0].GetInt64(), b=counts[1].GetInt64(), start=N(prev,"cursor");
        Check(a>=0 && b>=0 && a<=1000000 && b<=1000000 && a+b==N(source,"draws") &&
              N(source,"next")==N(cp,"cursor") && checked(start+2*Math.Max(a,b))==N(cp,"cursor"), "pair clock");
        var skip=source.GetProperty("retired");
        Check(skip.GetArrayLength()==Math.Abs(a-b),"retired length");
        int i=0;
        foreach(var c in skip.EnumerateArray())
            Check(c.GetInt64()==checked(start+2*(Math.Min(a,b)+i++)+(a<b?0:1)), "retired slot");
        var oldWeights=prev.GetProperty("model").GetProperty("theta");
        var weights=cp.GetProperty("model").GetProperty("theta");
        var v=cp.GetProperty("velocity");
        double rate=cp.GetProperty("optimizer").GetProperty("rate").GetDouble();
        for(int j=0;j<64;j++)
            Check(oldWeights[j].GetDouble()+rate*v[j].GetDouble()==weights[j].GetDouble(),"paired velocity");
        return true;
    }
