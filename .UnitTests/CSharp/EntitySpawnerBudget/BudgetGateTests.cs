using Xunit;

namespace EntitySpawnerBudget.Tests;

public sealed class BudgetGateTests
{
    [Fact]
    public void EmptyQueueStops()
        => Assert.False(BudgetGate.ShouldContinue(0, throttled: true, hasProcessed: false, 0, 2));

    [Fact]
    public void FirstEntryAlwaysRuns()
        => Assert.True(BudgetGate.ShouldContinue(1, throttled: true, hasProcessed: false, 999, 2));

    [Fact]
    public void ProcessedQueueStopsAfterBudget()
        => Assert.False(BudgetGate.ShouldContinue(1, throttled: true, hasProcessed: true, 3, 2));

    [Fact]
    public void UnthrottledQueueAlwaysRuns()
        => Assert.True(BudgetGate.ShouldContinue(1, throttled: false, hasProcessed: true, 999, 2));

    [Fact]
    public void ZeroOrNegativeBudgetDisablesDeferral()
    {
        Assert.Equal(0.0, BudgetGate.ParseBudgetMilliseconds("0"));
        Assert.Equal(0.0, BudgetGate.ParseBudgetMilliseconds("-1"));
        Assert.True(BudgetGate.ShouldContinue(10, throttled: true, hasProcessed: true, 999, 0.0));
    }

    [Theory]
    [InlineData(null, 0.25)]
    [InlineData("", 0.25)]
    [InlineData("invalid", 0.25)]
    [InlineData("0.1", 0.25)]
    [InlineData("1.5", 1.5)]
    [InlineData("99", 10.0)]
    public void ParseBudgetMillisecondsClampsPositiveValues(string? raw, double expected)
        => Assert.Equal(expected, BudgetGate.ParseBudgetMilliseconds(raw));

    [Fact]
    public void OnlyUnnetworkedProcessAllSuppressesNetworkEvents()
    {
        Assert.False(BudgetGate.SuppressNetworkEvents);

        var networked = BudgetGate.BeginProcess(createNetworkEvents: true);
        try
        {
            Assert.False(BudgetGate.SuppressNetworkEvents);
            var unnetworked = BudgetGate.BeginProcess(createNetworkEvents: false);
            try
            {
                Assert.True(BudgetGate.SuppressNetworkEvents);
                var nested = BudgetGate.BeginProcess(createNetworkEvents: false);
                try
                {
                    Assert.True(BudgetGate.SuppressNetworkEvents);
                }
                finally
                {
                    BudgetGate.EndProcess(nested);
                }
                Assert.True(BudgetGate.SuppressNetworkEvents);
            }
            finally
            {
                BudgetGate.EndProcess(unnetworked);
            }
            Assert.False(BudgetGate.SuppressNetworkEvents);
        }
        finally
        {
            BudgetGate.EndProcess(networked);
        }

        Assert.False(BudgetGate.SuppressNetworkEvents);
    }

    [Theory]
    [InlineData("deep_enemy_reinforce", true)]
    [InlineData("reinforce", false)]
    [InlineData("deep_hunter", false)]
    [InlineData(null, false)]
    public void SpawnPointFilterIsExact(string? tag, bool expected)
        => Assert.Equal(expected, SpawnPointFilter.Matches(tag));
}
