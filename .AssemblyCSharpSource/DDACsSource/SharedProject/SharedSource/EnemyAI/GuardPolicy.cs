namespace DDA.EnemyAI;

internal enum GuardAction { Guard, Notice, Aim, Engage, Listen, Investigate, Search, Hold, Return, Patrol }
internal enum CueKind { None, Footstep, Thermal, Gunshot, Report, LastSeen }

// These inputs can also be recorded and replayed without a game process.
internal readonly record struct GuardObservation(double Time, int Contact, CueKind Cue, double CueAge,
    bool AtCue, bool AwayFromPost, bool AnotherGuardResponding, bool SameDoorway, double CueDuration);

internal sealed class GuardPolicy(int tier)
{
    internal int Tier { get; } = tier;
    internal int RecentLosses { get; private set; }
    internal double ContactSince { get; private set; }
    private int contact;
    private double lastLoss = double.NegativeInfinity;
    private double lastAlertAt = double.NegativeInfinity;
    private double lastContactSince;
    private int previousContact;
    private bool alertedContact;

    internal static double FirstShotDelay(int tier) => tier < 6 ? 0.85 : tier < 8 ? 0.72 : 0.61;

    internal static GuardAction InitialAim(int tier, double elapsed) =>
        elapsed < (tier < 6 ? 0.32 : 0.23) ? GuardAction.Notice :
        elapsed < FirstShotDelay(tier) ? GuardAction.Aim : GuardAction.Engage;

    internal GuardAction Decide(GuardObservation observation, double alertShotBonus = 0.0)
    {
        double now = observation.Time;
        if (observation.Contact != 0)
        {
            if (contact != observation.Contact)
            {
                // Alerted guards (recent cue or active fight) skip Notice and raise weapon immediately,
                // while keeping a positive pre-aim delay before opening fire.
                bool wasCombat = contact != 0;
                alertedContact = wasCombat || now - lastAlertAt < 4.0;
                bool alreadyAiming = !wasCombat && previousContact == observation.Contact && now - lastLoss < 0.65;
                double credit = alreadyAiming ? System.Math.Clamp(lastLoss - lastContactSince, 0, 0.10) : 0;
                ContactSince = now - credit;
                contact = observation.Contact;
            }
            double elapsed = now - ContactSince;
            if (alertedContact)
            {
                double alertShot = Tier < 6 ? 0.45 : Tier < 8 ? 0.34 : 0.26;
                return elapsed < alertShot + alertShotBonus ? GuardAction.Aim : GuardAction.Engage;
            }
            return InitialAim(Tier,elapsed);
        }

        if (contact != 0)
        {
            RecentLosses = observation.SameDoorway && now - lastLoss < 12 ? RecentLosses + 1 : 1;
            previousContact = contact;
            lastContactSince = ContactSince;
            contact = 0;
            lastLoss = now;
            lastAlertAt = now;
        }
        double memory = Tier < 6 ? 3.5 : 5.5;
        if (observation.Cue == CueKind.None || observation.CueAge >= memory)
        {
            return observation.AwayFromPost ? GuardAction.Return : GuardAction.Guard;
        }
        lastAlertAt = now;
        if (observation.CueDuration < 0.28 && observation.Cue != CueKind.LastSeen) { return GuardAction.Listen; }
        bool protectPost = Tier >= 6 && observation.AnotherGuardResponding;
        bool repeatedLure = Tier >= 8 && RecentLosses >= 2 && now - lastLoss < 12 && observation.SameDoorway;
        if (protectPost || repeatedLure)
        {
            return observation.AwayFromPost ? GuardAction.Return : GuardAction.Hold;
        }
        return observation.AtCue ? GuardAction.Search : GuardAction.Investigate;
    }
}
