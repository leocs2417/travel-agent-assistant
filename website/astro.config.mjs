// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
  site: process.env.SHOWCASE_SITE_URL,
  output: 'static',
  server: { host: '127.0.0.1', port: 4321 },
  integrations: [
    starlight({
      title: '智能旅行助手',
      logo: { src: './public/favicon.svg' },
      description: '智能旅行规划助手的项目与工程案例。',
      defaultLocale: 'root',
      locales: { root: { label: '简体中文', lang: 'zh-CN' } },
      favicon: '/favicon.svg',
      components: {
        MarkdownContent: './src/components/MarkdownContent.astro',
        Search: './src/components/HiddenSearch.astro',
      },
      social: [
        { icon: 'github', label: 'GitHub', href: 'https://github.com/leocs2417/travel-agent-assistant' },
      ],
      customCss: ['./src/styles/showcase.css'],
      sidebar: [
        { label: '首页', link: '/' },
        { label: '产品介绍', items: ['overview', 'demo'] },
        { label: '技术架构', items: ['architecture', 'stack', 'agent-workflows', 'mcp-data'] },
        { label: '核心实现', items: ['planning', 'revision', 'task-state'] },
        { label: '工程实践', items: ['agent-evaluation', 'reliability', 'engineering'] },
        { label: '项目总结', items: ['outcomes'] },
      ],
    }),
  ],
});
