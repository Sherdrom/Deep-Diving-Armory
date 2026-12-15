#nullable enable
using System;

// One instance per game. IDs and adjacency never become policy features.
public sealed class RouteContextPort
{
    readonly string episode;
    readonly int[] ids;
    readonly int[][] links;

    static void Check(bool ok, string reason)
    {
        if (!ok) throw new FormatException(reason);
    }

    // Pin an independent snapshot. A legacy session must omit both arrays.
    public RouteContextPort(string game, int[]? rooms, int[][]? graph)
    {
        Check(!string.IsNullOrWhiteSpace(game), "game");
        episode = game;
        if (rooms == null && graph == null)
        {
            ids = Array.Empty<int>();
            links = Array.Empty<int[]>();
            return;
        }
        if (rooms == null || graph == null || rooms.Length < 2 || rooms.Length != graph.Length)
            throw new FormatException("graph shape");
        ids = (int[])rooms.Clone();
        links = new int[ids.Length][];
        for (int i = 0; i < ids.Length; i++)
        {
            Check(ids[i] > (i == 0 ? 0 : ids[i-1]), "room order");
            var edges = graph[i] ?? throw new FormatException("missing edges");
            links[i] = (int[])edges.Clone();
            int prev = -1;
            foreach (int j in links[i])
            {
                Check(j > prev && j < ids.Length && j != i, "edge order or index");
                prev = j;
            }
        }
        for (int i = 0; i < ids.Length; i++)
            foreach (int j in links[i])
                Check(Array.BinarySearch(links[j], i) >= 0, "one-way edge");
    }

    long Walk(int start, int[] distance, int[] queue)
    {
        Array.Fill(distance, -1);
        distance[start] = 0;
        queue[0] = start;
        long sum = 0;
        for (int head = 0, end = 1; head < end; head++)
        {
            int i = queue[head];
            if (distance[i] == 6) continue;
            foreach (int j in links[i])
            {
                if (distance[j] >= 0) continue;
                distance[j] = distance[i] + 1;
                sum += 60 / distance[j];
                queue[end++] = j;
            }
        }
        return sum;
    }

    // Pass the graph actually used to enumerate these legal rooms, not a lookup by layout.
    // null means legacy six columns. A present graph with K=0 yields an empty column.
    public double[]? Read(string game, int[]? rooms, int[][]? graph, int origin,
                          int[] legal, int[] rowIds, double[][] rows)
    {
        Check(game == episode && origin > 0, "game or origin");
        if (legal == null || rowIds == null || rows == null || legal.Length > 64 ||
            legal.Length != rows.Length || legal.Length != rowIds.Length)
            throw new FormatException("candidate count");
        for (int k = 0; k < legal.Length; k++)
        {
            Check(legal[k] > (k == 0 ? 0 : legal[k-1]) && legal[k] != origin &&
                  legal[k] == rowIds[k], "descriptor order");
            var x = rows[k];
            if (x == null || x.Length != 6) throw new FormatException("six columns");
            foreach (double v in x) Check(v >= 0 && v <= 1, "descriptor range");
            bool hops = false, degree = false;
            for (int d = 1; d <= 6; d++) hops |= x[3] == 1d / d;
            for (int d = 1; d <= 5; d++) degree |= x[5] == d / 5d;
            Check(hops && degree, "descriptor domain");
        }
        if (ids.Length == 0 && rooms == null && graph == null) return null;
        if (rooms == null || graph == null || ids.Length == 0 ||
            !ids.AsSpan().SequenceEqual(rooms) || graph.Length != links.Length)
            throw new FormatException("graph binding");
        for (int i = 0; i < links.Length; i++)
            Check(graph[i] != null && links[i].AsSpan().SequenceEqual(graph[i]), "graph changed");

        int source = Array.BinarySearch(ids, origin);
        Check(source >= 0, "unknown origin");
        var distance = new int[ids.Length];
        var queue = new int[ids.Length];
        Walk(source, distance, queue);
        int count = 0;
        for (int j = 0; j < ids.Length; j++)
        {
            if (distance[j] <= 0) continue;
            Check(count < legal.Length && legal[count] == ids[j], "legal coverage");
            Check(rows[count][3] == 1d / distance[j] &&
                  rows[count][5] == Math.Min(5, links[j].Length) / 5d, "graph facts");
            count++;
        }
        Check(count == legal.Length, "extra candidate");
        var column = new double[count];
        for (int k = 0; k < count; k++)
            column[k] = Walk(Array.BinarySearch(ids, legal[k]), distance, queue) / (60d * (ids.Length - 1));
        return column;
    }
}
