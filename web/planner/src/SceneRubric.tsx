export type RubricReference={version:string;sha256:string};
export function SceneRubric({rubric}:{rubric?:RubricReference}){
  return <details aria-label="Scene suitability criteria"><summary>How scenes are judged</summary>
    {rubric?<><p>Rubric: {rubric.version}</p>
      <dl><dt>Task fit</dt><dd>Look for the action or outcome in the saved task. A shared topic or a familiar editor is insufficient.</dd>
      <dt>Interruption</dt><dd>Propose a completion point, transition or pause. An unfinished explanation can be disruptive; uncertain timing remains unknown.</dd>
      <dt>Workflow currency</dt><dd>Use explicit version or compatibility evidence. An old-looking interface does not prove obsolescence.</dd></dl>
      <p>Unknown currency remains visible and does not alone block selection. A task match and proposed break still require human playback review. Video access and natural breaks are not verified by these labels.</p>
      <p>Rubric fingerprint: <code style={{overflowWrap:'anywhere'}}>{rubric.sha256}</code></p></>
      :<p>This original plan or assessment uses the earlier saved scan instructions. New rubric wording is not applied to it retroactively. Review task fit, interruption and currency through playback.</p>}
  </details>;
}
