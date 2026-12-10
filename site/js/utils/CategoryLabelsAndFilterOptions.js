// Labels and option lists for categories and filters.

export const CATEGORY_LABELS = {
  programming_language: "Languages", framework: "Frameworks", database: "Databases", cloud: "Cloud",
  devops: "DevOps", data_ai: "Data & AI", os: "Operating systems", networking: "Networking",
  systems_infrastructure: "Systems & Infrastructure", security: "Security", enterprise_software: "Enterprise software", embedded_automation: "Embedded & automation",
  tool: "Tools", methodology: "Methods", other: "Other",
};
export const categoryLabel = (c) => CATEGORY_LABELS[c] || c;
export const TIME_WINDOW_OPTIONS = { "30d": "Last 30 days", "4w": "Last 4 weeks", "12w": "Last 12 weeks" };
export const REQUIREMENT_OPTIONS = { all: "All mentions", required: "Required only", nice: "Nice to have only" };
export const SORT_OPTIONS = { postings: "Most postings", rising: "Biggest risers", falling: "Biggest fallers", name: "Name" };
/** Rows shown in the skills table before "Show more". */
export const SKILLS_TABLE_PAGE_SIZE = 25;
