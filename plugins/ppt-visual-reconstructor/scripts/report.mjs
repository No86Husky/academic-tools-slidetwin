// The report file stays authoritative. Do not echo full stdout into the model context.
const limit = 6;

export function summarize(report) {
  const {
    slides, operations, protected_objects, renders, review_regions, review_samples,
    warnings, reference_image, candidate_path, reference_path, source_path,
    source_scene_plan, ...result
  } = report;
  if (warnings) {
    result.warning_count = warnings.length;
    result.warnings = warnings.slice(0, limit);
  }
  if (review_regions) {
    // Preserve the exact row order of review-pairs.png. Full crop boxes stay on disk.
    result.review_regions = (review_samples ?? review_regions).slice(0, limit)
      .map(({crop, ...tile}) => tile);
  }
  if (renders) {
    result.render_count = renders.length;
    result.renders = renders.slice(0, limit);
  }
  if (slides) {
    const fonts = new Set();
    const sizes = new Set();
    const issues = [];
    let objects = 0;
    function inspect(shape, slide) {
      objects++;
      const style = shape.text_style;
      for (const font of shape.fonts ?? [style?.font_name, style?.font_east_asian]) {
        if (font) fonts.add(font);
      }
      for (const size of shape.font_sizes_hundredth_pt ?? []) sizes.add(size / 100);
      if (style?.font_size_pt) sizes.add(style.font_size_pt);
      if (style?.overflow) issues.push({ slide, address: shape.address, issue: "text bounds" });
      for (const child of shape.children ?? []) inspect(child, slide);
    }
    for (const slide of slides) {
      for (const shape of slide.objects) inspect(shape, slide.slide_number);
      for (const name of slide.summary?.potential_overflow_objects ?? []) {
        issues.push({ slide: slide.slide_number, name, issue: "off slide" });
      }
    }
    result.objects = objects;
    result.font_count = fonts.size;
    result.fonts = [...fonts].slice(0, 12);
    result.size_count = sizes.size;
    const sortedSizes = [...sizes].sort((a,b) => a-b);
    // Keep both the smallest labels and largest headings when the list is long.
    result.sizes_pt = sortedSizes.length <= 16 ? sortedSizes :
      [...sortedSizes.slice(0, 8), ...sortedSizes.slice(-8)];
    if (sortedSizes.length > 16) result.omitted_size_count = sortedSizes.length - 16;
    result.issue_count = issues.length;
    result.issues = issues.slice(0, limit);
    if (slides[0]?.render_path) result.first_render = slides[0].render_path;
  }
  return result;
}

export function makePayload(report, reportPath, reportError, execution, detail) {
  const valid = report !== null && typeof report === "object" && !Array.isArray(report);
  const success = execution.exit_code === 0 && !execution.timed_out && valid &&
    !reportError && report.success !== false;
  const payload = { success, report_path: reportPath };
  if (valid) payload.report = detail === "summary" ? summarize(report) : report;
  if (detail === "debug") {
    payload.execution = execution;
    payload.report_error = reportError;
  }
  if (!success) {
    payload.exit_code = execution.exit_code;
    payload.error = (execution.timed_out ? "Tool timed out" :
      report?.error || reportError || execution.stderr || execution.stdout || "Missing tool report").slice(-1200);
  }
  return payload;
}
