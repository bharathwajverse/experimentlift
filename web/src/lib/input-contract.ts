import { z } from "zod";

export const createExperiment = z.strictObject({ experiment_key: z.string().trim().min(1).max(128) });
export const createRevision = z.strictObject({
  allocation: z.strictObject({ control: z.number().positive().lt(1), treatment: z.number().positive().lt(1) }),
  practical_threshold: z.number().nonnegative().finite(), started_at: z.iso.datetime({ offset: true }),
  ends_at: z.iso.datetime({ offset: true }),
  analysis: z.strictObject({ alpha: z.number().positive().lt(1), srm_alpha: z.number().positive().lt(1).optional(),
    srm_min_sample: z.number().int().positive().optional(), outcome_absence_means_no_conversion: z.boolean().optional() }).optional(),
}).refine((value) => Math.abs(value.allocation.control + value.allocation.treatment - 1) < 1e-10 &&
  Date.parse(value.ends_at) > Date.parse(value.started_at));
