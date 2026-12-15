"""Verify the historical timing summaries without repeating elapsed-time experiments."""
from itertools import permutations
import hashlib
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0,str(Path(__file__).parent))
from capacity import LIBRARY, SOURCE, PIN, ledger, require
from replay_bench import ARCHIVE, RECEIPT, PASSES


def summary(root, library):
    p = library/SOURCE
    require(hashlib.sha256(p.read_bytes()).hexdigest()==PIN, "base archive")
    _,_,base,_,progress = ledger(p)
    old = json.loads((root/"published.json").read_bytes())
    require(old["diagnosticOnly"] and old["source"]==PIN and len(old["results"])==25,
            "published trial")
    saved = []
    for i,(trial,ref) in enumerate(zip(old["results"],base["archives"])):
        a = trial["seconds"]
        order = ["system","other"] if i%2==0 else ["other","system"]
        require(trial["wave"]==i+1 and trial["order"]==order and min(a.values())>0
                and trial["archive"]==ref["sha256"] and trial["receipt"]==ref["receipt"],
                "published wave")
        saved.append(a["system"]-a["other"])
    for k in ("system","other"):
        times=[r["seconds"][k] for r in old["results"]]
        require(sum(times)==old["total_s"][k] and statistics.median(times)==old["median_s"][k],
                "published clocks")
    require(abs(sum(saved)-old["saved_s"])<1e-8 and statistics.median(saved)==old["medianSaving_s"]
            and sum(x>0 for x in saved)==old["wins"], "paired difference")
    fresh=json.loads((root/"replay.json").read_bytes())
    require(fresh["diagnosticOnly"] and fresh["archive"]==ARCHIVE and fresh["receipt"]==RECEIPT and
            [tuple(x["order"]) for x in fresh["rounds"]]==list(permutations(PASSES)), "pilot trial")
    med={}
    for k in PASSES:
        group=[r["results"][k] for r in fresh["rounds"]]
        require(all(a["variant"]==k and a["seconds"]>0 and a["identical"] is True for a in group),
                "pilot runs")
        if k=="decoder":
            require(all(a["candidate"]==dict(files=40,lines=734142) for a in group), "decoder coverage")
        series=[x["seconds"] for x in group]
        med[k]=statistics.median(series)
        require(fresh["summary"][k]==dict(median=med[k],low=min(series),high=max(series),
                    peakBytes=max(x["rss"] for x in group),version=group[0]["version"]), "pilot clocks")
    pilot = json.loads((root/"observed.json").read_bytes())
    require(pilot["source"]==ARCHIVE and pilot["receipt"]==RECEIPT, "timer source")
    work = pilot["times"]["work_s"]
    base_elapsed = progress["changed"]-progress["started"]
    # A normal wave checks at archive creation and publication. This pilot also
    # checks an external extraction. Only substitute these stages, keeping all else.
    adjusted = {k:work-3*(med["system"]-v) for k,v in med.items()}
    return dict(publishedCheckSeconds=old["total_s"], fasterWaves=old["wins"],
                pilotMedian_s=med, whatIfOnly=dict(
                    publishedGamesHour=360000/(base_elapsed-2*sum(saved)),
                    pilotGamesHour={k:28800/v for k,v in adjusted.items()}))


if __name__=="__main__":
    print(json.dumps(summary(Path(sys.argv[1]),LIBRARY),sort_keys=True,separators=(",",":")))
