/* Capability badges use fixed labels; highlight and tooltip carry the state. */
export function capabilityBadges(model) {
  const visionTitle =
    model.vision === true
      ? "支持多模态输入"
      : model.vision === false
        ? "不支持多模态输入"
        : "提供商未声明多模态能力";
  const boolTitle = (value, name) =>
    typeof value === "boolean" ? "" : `提供商未声明${name}能力`;

  return [
    {
      label: "多模态",
      cls: model.vision === true ? "on" : "none",
      title: visionTitle,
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
