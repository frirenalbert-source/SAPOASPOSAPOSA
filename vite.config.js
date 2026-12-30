export default ({mode}) => ({
  base: "./",
  build: mode === "standalone"
    ? {assetsInlineLimit: 3000000, outDir: "inline", chunkSizeWarningLimit: 3200}
    : {assetsInlineLimit: 100000},
});
