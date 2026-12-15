#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.Json;
using DDA.Research.Intent;

internal static class Driver
{
    static void Replay(IntentModel model, TextReader input, TextWriter output)
    {
        IntentMemory? state = null;
        var games = new HashSet<string>(StringComparer.Ordinal);
        int line = 0;
        try
        {
            while (input.ReadLine() is string text)
            {
                line++;
                using var doc = JsonDocument.Parse(text);
                var e = doc.RootElement;
                Wire.Fields(e,"game","seat","frame","call","origin","ranked","goal","options","selected");
                var turn = new Turn(e.GetProperty("game").GetString()!,e.GetProperty("seat").GetString()!,
                    e.GetProperty("frame").GetInt32(),e.GetProperty("call").GetInt32(),e.GetProperty("origin").GetInt32());
                if (state?.Game != turn.Game || state == null)
                {
                    state?.Close();
                    Wire.Require(games.Add(turn.Game), "noncontiguous game");
                    state = new IntentMemory(model,turn.Game);
                }
                var prediction = state.Enter(turn);
                var target = e.GetProperty("goal");
                var row = e.GetProperty("selected");
                state.Complete(turn,e.GetProperty("ranked").GetBoolean(),
                    target.ValueKind == JsonValueKind.Null ? null : target.GetInt32(),
                    e.GetProperty("options").GetInt32(),row.ValueKind == JsonValueKind.Null ? null : Wire.Vector(row,6));
                output.WriteLine(JsonSerializer.Serialize(prediction));
            }
            state?.Close();
        }
        catch (Exception ex)
        {
            throw new InvalidDataException($"event {line}: {ex.Message}", ex);
        }
    }

    public static int Main(string[] args)
    {
        try
        {
            if (args.Length != 4) throw new ArgumentException("MODEL SHA EVENTS OUTPUT");
            var model = new IntentModel(File.ReadAllBytes(args[0]),args[1]);
            using TextReader input = args[2] == "-" ? Console.In :
                new StreamReader(args[2],new UTF8Encoding(false,true),false);
            if (args[3] == "-") Replay(model,input,Console.Out);
            else
            {
                string dest = Path.GetFullPath(args[3]);
                if (File.Exists(dest)) throw new IOException("output exists");
                string work = dest + "." + Guid.NewGuid().ToString("N") + ".partial";
                try
                {
                    using (var writer = new StreamWriter(new FileStream(work,FileMode.CreateNew,FileAccess.Write),
                                                         new UTF8Encoding(false))) Replay(model,input,writer);
                    File.Move(work,dest);
                }
                finally { File.Delete(work); }
            }
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
}
