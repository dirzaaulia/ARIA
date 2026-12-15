import coreWebVitals from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

const eslintConfig = [
  ...coreWebVitals,
  ...typescript,
  {
    rules: {
      // React Compiler-era rule introduced with eslint-config-next 16. Existing
      // "sync state from props/storage in an effect" code is tracked as warnings
      // and is refactored per component; do not add new ones.
      "react-hooks/set-state-in-effect": "warn",
    },
  },
];

export default eslintConfig;
