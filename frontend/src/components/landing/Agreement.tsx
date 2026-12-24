import { useState } from "react";
import { SurveyDiagram, type SurveyState } from "../SurveyDiagram";
import { Segmented } from "../ui/Segmented";

/** Three sources drawn as bearings: they cross at one point, or they do not. */
export function Agreement() {
  const [state, setState] = useState<SurveyState>("miss");
  return (
    <div>
      <Segmented
        label="Example"
        value={state}
        onChange={setState}
        options={[
          { id: "miss", label: "Sources disagree" },
          { id: "fix", label: "Sources agree" },
        ]}
      />
      <SurveyDiagram key={state} state={state} className="mt-4 max-w-md" />
    </div>
  );
}
