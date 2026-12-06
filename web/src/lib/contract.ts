import { z } from "zod";

export const uuid = z.uuid();
export const experiment = z.strictObject({
  id: uuid,
  workspace_id: uuid,
  experiment_key: z.string().min(1).max(128),
  created_at: z.iso.datetime({ offset: true }),
});
export const revision = z.strictObject({
  id: uuid,
  workspace_id: uuid,
  experiment_id: uuid,
  number: z.number().int().positive(),
  state: z.enum(["draft", "active", "closed"]),
  configuration: z.record(z.string(), z.unknown()),
  configuration_hash: z.string().regex(/^[a-f0-9]{64}$/),
  created_at: z.iso.datetime({ offset: true }),
});
export const apiError = z.strictObject({ code: z.string(), message: z.string() });

const page = <T extends z.ZodType, C extends z.ZodType>(item: T, cursor: C) => z.strictObject({
  success: z.literal(true),
  data: z.array(item).max(100),
  error: z.null(),
  pagination: z.strictObject({ next_cursor: cursor.nullable() }),
});

export const experimentPage = page(experiment, uuid);
export const revisionPage = page(revision, z.number().int().positive());
export const experimentEnvelope = z.strictObject({ success: z.literal(true), data: experiment, error: z.null() });
export const revisionEnvelope = z.strictObject({ success: z.literal(true), data: revision, error: z.null() });
export const membershipEnvelope = z.strictObject({ success: z.literal(true),
  data: z.strictObject({ workspace_id: uuid, role: z.enum(["owner", "member"]) }), error: z.null() });
export const errorEnvelope = z.strictObject({ success: z.literal(false), data: z.null(), error: apiError });

export type Experiment = z.infer<typeof experiment>;
export type Revision = z.infer<typeof revision>;
export const parseExperimentPage = (value: unknown) => experimentPage.parse(value);
export const parseRevisionPage = (value: unknown) => revisionPage.parse(value);
