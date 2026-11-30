This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Portfolio y API

Para servir `/p/[slug]` desde el backend FastAPI (en lugar del demo), definí en `.env.local`:

```bash
PORTFOLIO_API_URL=http://localhost:8000/api/v1
```

Sin esa variable, las páginas públicas usan los datos de `src/portfolio/demo.ts`.

## Feature flags (v1)

Los módulos con datos de ejemplo están apagados por defecto. Para demos internas, definí en `.env.local` o en las variables de entorno del deploy:

```bash
NEXT_PUBLIC_ENABLE_OFFERS=true     # /app/ofertas
NEXT_PUBLIC_ENABLE_EMPLOYERS=true  # /empresas
```

Con los flags apagados, esas rutas muestran una pantalla de «próximamente» y sus enlaces se ocultan de la navegación.

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
