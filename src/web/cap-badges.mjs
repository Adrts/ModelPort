/* Capability badges use fixed labels; highlight and tooltip carry the state. */
export function capabilityBadges(model) {
  const nativeVision = model.nativeVision === true;
  const visionState =
    model.vision === true
      ? model.sources?.vision === "manual" && !nativeVision
        ? "forced"
        : "native"
      : model.vision === false && nativeVision
        ? "disabled"
        : model.vision == null
        ? "unknown"
        : "off";

  const visionTitles = {
    native: "原生多模态",
    forced: "手动开启的多模态，提供商未声明支持",
    disabled: "原生多模态，已手动关闭",
    unknown: "提供商未声明多模态能力",
    off: "不支持多模态",
  };
  const boolTitle = (value, name) =>
    typeof value === "boolean" ? "" : `提供商未声明${name}能力`;

  return [
    {
      label: "多模态",
      cls: visionState === "native" ? "on" : visionState === "forced" ? "forced" : "none",
      title: visionTitles[visionState],
    },
    {
      label: "推理",
      cls: model.reasoning === true ? "reason" : "none",
      title: boolTitle(model.reasoning, "推理"),
    },
    {
      label: "工具",
      cls: model.tools === true ? "on" : "none",
      title: boolTitle(model.tools, "工具"),
    },
  ];
}
