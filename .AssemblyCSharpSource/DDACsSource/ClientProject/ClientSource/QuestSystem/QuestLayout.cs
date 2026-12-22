namespace DeepDivingArmory.Quests;

internal readonly record struct Box(int X, int Y, int Width, int Height)
{
    internal int Right => X + Width;
    internal int Bottom => Y + Height;
    internal Box Inset(int n) => new(X + n, Y + n, Math.Max(1, Width - 2 * n), Math.Max(1, Height - 2 * n));
    internal Box Cell(int i, int count, int gap)
    {
        int width = Width - gap * (count - 1);
        int start = i * width / count;
        return new(X + start + i * gap, Y, (i + 1) * width / count - start, Height);
    }
}

internal sealed class QuestLayout
{
    internal readonly Box Left, Right, Publisher, Filters, FiltersRow2, List, Summary, Header, Body, Actions;
    internal readonly int Gap, Padding, Row;
    internal QuestLayout(int width, int height, float scale)
    {
        int Px(float n) => Math.Max(1, (int)MathF.Round(n * scale));
        Gap = Px(9);
        Padding = Px(7);
        Row = Math.Clamp(Px(33), 12, Math.Max(12, height / 10));
        var area = new Box(0, 0, width, height).Inset(Px(8));
        int left = (area.Width - Gap) / 3;
        Left = new(area.X, area.Y, left, area.Height);
        Right = new(Left.Right + Gap, area.Y, area.Width - left - Gap, area.Height);
        var l = Left.Inset(Padding);
        var r = Right.Inset(Padding);
        Publisher = new(l.X, l.Y, l.Width, Row + Padding);
        Filters = new(l.X, Publisher.Bottom + Padding, l.Width, Row);
        int row2H = Math.Max(12, Row - Px(4));
        FiltersRow2 = new(l.X, Filters.Bottom + Math.Max(2, Padding / 2), l.Width, row2H);
        Summary = new(l.X, l.Bottom - Row, l.Width, Row);
        List = new(l.X, FiltersRow2.Bottom + Padding, l.Width, Summary.Y - FiltersRow2.Bottom - 2 * Padding);
        Actions = new(r.X, r.Bottom - Row, r.Width, Row);
        Header = new(r.X, r.Y, r.Width, Math.Min(Px(95), r.Height / 3));
        Body = new(r.X, Header.Bottom + Padding, r.Width, Actions.Y - Header.Bottom - 2 * Padding);
    }

    internal static int SidebarLimit(int height, int count, int spacing) =>
        Math.Max(1, (height - Math.Max(0, count - 1) * spacing) / Math.Max(1, count));

    internal static (Box Avatar, Box Meta) Sender(int width, int height, int gap)
    {
        int side = Math.Min(height, width / 4);
        return (new(0, 0, side, side), new(side + gap, 0, width - side - gap, height));
    }

    internal static (Box Label, Box Count) Objective(int width, int height, int measured, int gap)
    {
        int count = Math.Min(measured, width / 2);
        return (new(0, 0, width - count - gap, height), new(width - count, 0, count, height));
    }
}

internal static class QuestRichText
{
    private static bool IsEndTag(ReadOnlySpan<char> tag) =>
        tag.Equals("end", StringComparison.OrdinalIgnoreCase) || tag.Equals("color:end", StringComparison.OrdinalIgnoreCase);

    internal static string Plain(string text)
    {
        if (string.IsNullOrEmpty(text) || text.IndexOf('‖') < 0) { return text; }
        var sb = new System.Text.StringBuilder(text.Length);
        for (int i = 0; i < text.Length;)
        {
            if (text[i] == '‖')
            {
                int end = text.IndexOf('‖', i + 1);
                if (end >= 0) { i = end + 1; continue; }
            }
            sb.Append(text[i++]);
        }
        return sb.ToString();
    }

    internal static string CleanDescription(string text)
    {
        if (string.IsNullOrEmpty(text)) { return ""; }
        var sb = new System.Text.StringBuilder(text.Length);
        for (int i = 0; i < text.Length;)
        {
            char ch = text[i];
            if (ch is '(' or '（')
            {
                int depth = 1, j = i + 1;
                while (j < text.Length && depth > 0)
                {
                    if (text[j] == '‖')
                    {
                        int tagEnd = text.IndexOf('‖', j + 1);
                        if (tagEnd >= 0) { j = tagEnd + 1; continue; }
                    }
                    if (text[j] is '(' or '（') { depth++; }
                    else if (text[j] is ')' or '）') { depth--; }
                    j++;
                }
                if (depth == 0) { i = j; continue; }
            }
            sb.Append(ch);
            i++;
        }
        string stripped = StripEmptyTags(sb.ToString());
        var lines = stripped.Replace("\r\n", "\n").Split('\n');
        var kept = new List<string>(lines.Length);
        foreach (string raw in lines)
        {
            string line = raw.Trim();
            if (Plain(line).Trim().Length > 0) { kept.Add(line); }
        }
        return string.Join("\n", kept);
    }

    private static string StripEmptyTags(string text)
    {
        if (text.IndexOf('‖') < 0) { return text; }
        while (true)
        {
            var sb = new System.Text.StringBuilder(text.Length);
            bool changed = false;
            for (int i = 0; i < text.Length;)
            {
                if (text[i] == '‖')
                {
                    int openEnd = text.IndexOf('‖', i + 1);
                    if (openEnd > i + 1 && !IsEndTag(text.AsSpan(i + 1, openEnd - i - 1)))
                    {
                        int scan = openEnd + 1;
                        while (scan < text.Length && char.IsWhiteSpace(text[scan])) { scan++; }
                        if (scan < text.Length && text[scan] == '‖')
                        {
                            int closeEnd = text.IndexOf('‖', scan + 1);
                            if (closeEnd > scan + 1 && IsEndTag(text.AsSpan(scan + 1, closeEnd - scan - 1)))
                            {
                                i = closeEnd + 1;
                                changed = true;
                                continue;
                            }
                        }
                    }
                }
                sb.Append(text[i++]);
            }
            if (!changed) { return sb.ToString(); }
            text = sb.ToString();
        }
    }

    internal static string Truncate(string text, int keepVisible, bool ellipsis)
    {
        if (text.IndexOf('‖') < 0)
        {
            string cut = text.Length <= keepVisible ? text : text[..Math.Max(0, keepVisible)];
            return ellipsis ? cut + "..." : cut;
        }
        var sb = new System.Text.StringBuilder(text.Length + 8);
        int visible = 0, openTags = 0;
        for (int i = 0; i < text.Length;)
        {
            if (text[i] == '‖')
            {
                int end = text.IndexOf('‖', i + 1);
                if (end > i)
                {
                    if (IsEndTag(text.AsSpan(i + 1, end - i - 1)))
                    {
                        if (openTags > 0) { openTags--; sb.Append(text, i, end - i + 1); }
                    }
                    else if (visible < keepVisible)
                    {
                        openTags++;
                        sb.Append(text, i, end - i + 1);
                    }
                    i = end + 1;
                    continue;
                }
            }
            if (visible >= keepVisible) { break; }
            sb.Append(text[i++]);
            visible++;
        }
        if (ellipsis) { sb.Append("..."); }
        for (int t = 0; t < openTags; t++) { sb.Append("‖end‖"); }
        return sb.ToString();
    }
}
