import { PageLayout, SharedLayout } from "./quartz/cfg"
import * as Component from "./quartz/components"

const explorer = Component.Explorer({
  title: "知识导航",
  folderDefaultState: "collapsed",
  folderClickBehavior: "collapse",
  useSavedState: true,
  mapFn: (node) => {
    const folderLabels: Record<string, string> = {
      syntheses: "会议综述",
      surveys: "专题综述",
      proposals: "研究提案",
      catalog: "全量目录",
      concepts: "核心概念",
      entities: "系统实体",
      papers: "论文笔记",
    }
    if (node.isFolder && folderLabels[node.slugSegment]) {
      node.displayName = folderLabels[node.slugSegment]
    }
  },
  sortFn: (a, b) => {
    const folderOrder: Record<string, number> = {
      syntheses: 1,
      surveys: 2,
      proposals: 3,
      catalog: 4,
      concepts: 5,
      entities: 6,
      papers: 7,
    }
    if (a.isFolder && b.isFolder) {
      const oa = folderOrder[a.slugSegment] ?? 99
      const ob = folderOrder[b.slugSegment] ?? 99
      if (oa !== ob) return oa - ob
    }
    if ((!a.isFolder && !b.isFolder) || (a.isFolder && b.isFolder)) {
      return a.displayName.localeCompare(b.displayName, undefined, {
        numeric: true,
        sensitivity: "base",
      })
    }
    return a.isFolder ? -1 : 1
  },
})

// components shared across all pages
export const sharedPageComponents: SharedLayout = {
  head: Component.Head(),
  header: [],
  afterBody: [],
  footer: Component.Footer({
    links: {
      GitHub: "https://github.com/lqhl/awesome-system-papers",
    },
  }),
}

// components for pages that display a single page (e.g. a single note)
export const defaultContentPageLayout: PageLayout = {
  beforeBody: [
    Component.ConditionalRender({
      component: Component.Breadcrumbs(),
      condition: (page) => page.fileData.slug !== "index",
    }),
    Component.ArticleTitle(),
    Component.ConditionalRender({
      component: Component.ContentMeta(),
      condition: (page) => page.fileData.slug !== "index",
    }),
    Component.ConditionalRender({
      component: Component.TagList(),
      condition: (page) => page.fileData.slug !== "index",
    }),
  ],
  left: [
    Component.PageTitle(),
    Component.MobileOnly(Component.Spacer()),
    Component.Flex({
      components: [
        {
          Component: Component.Search(),
          grow: true,
        },
        { Component: Component.Darkmode() },
        { Component: Component.ReaderMode() },
      ],
    }),
    explorer,
  ],
  right: [
    Component.Graph(),
    Component.ConditionalRender({
      component: Component.DesktopOnly(Component.TableOfContents()),
      condition: (page) => page.fileData.slug !== "index",
    }),
    Component.ConditionalRender({
      component: Component.Backlinks(),
      condition: (page) => page.fileData.slug !== "index",
    }),
  ],
}

// components for pages that display lists of pages  (e.g. tags or folders)
export const defaultListPageLayout: PageLayout = {
  beforeBody: [Component.Breadcrumbs(), Component.ArticleTitle(), Component.ContentMeta()],
  left: [
    Component.PageTitle(),
    Component.MobileOnly(Component.Spacer()),
    Component.Flex({
      components: [
        {
          Component: Component.Search(),
          grow: true,
        },
        { Component: Component.Darkmode() },
      ],
    }),
    explorer,
  ],
  right: [],
}
