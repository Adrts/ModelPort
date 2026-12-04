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
      label: "视频",
      cls: model.video === true ? "on" : "none",
      title: boolTitle(model.video, "视频输入"),
    },
    {
      label: "文件",
      cls: model.pdf === true ? "on" : "none",
      title: boolTitle(model.pdf, "文件输入"),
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
    {
      label: "结构化",
      cls: model.structuredOutput === true ? "on" : "none",
      title: boolTitle(model.structuredOutput, "结构化输出"),
    },
    {
      label: "联网",
      cls: model.webSearch === true ? "on" : "none",
      title: boolTitle(model.webSearch, "原生联网"),
    },
  ];
}
