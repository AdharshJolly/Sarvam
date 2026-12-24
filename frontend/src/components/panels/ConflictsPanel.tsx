import { useEvidence } from "../../state/EvidenceContext";
import { slotPathMap } from "../../state/selectors";
import { useSession } from "../../state/useRunSession";
import { ConflictList } from "../ConflictList";
import { StudyDisagreements } from "../StudyDisagreements";

export function ConflictsPanel() {
  const { view } = useSession();
  const ev = useEvidence();
  if (view.run?.research_type === "academic") {
    return (
      <StudyDisagreements
        review={view.review ?? {}}
        claims={Object.values(view.claims)}
        slotNames={slotPathMap(view)}
        onOpenClaim={(id) => ev.open([id])}
      />
    );
  }
  return (
    <ConflictList
      conflicts={Object.values(view.conflicts)}
      claims={new Map(Object.entries(view.claims))}
      slotNames={slotPathMap(view)}
      onCompare={ev.open}
    />
  );
}
