// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {ReportIntegrityAnchor} from "../src/ReportIntegrityAnchor.sol";

/// Usage (testnet only):
///   forge script script/Deploy.s.sol --rpc-url $RPC_URL --broadcast \
///     --private-key $DEPLOYER_PRIVATE_KEY
/// Env: ADMIN_ADDRESS (multisig where possible), ANCHOR_ADDRESS (relayer).
/// Never commit keys. Do not run against mainnet without a project decision.
contract Deploy is Script {
    function run() external {
        address admin = vm.envAddress("ADMIN_ADDRESS");
        address anchorer = vm.envAddress("ANCHOR_ADDRESS");
        require(block.chainid != 1, "mainnet deployment is not approved");

        vm.startBroadcast();
        ReportIntegrityAnchor c = new ReportIntegrityAnchor(admin, anchorer);
        vm.stopBroadcast();

        console.log("chainId", block.chainid);
        console.log("ReportIntegrityAnchor", address(c));
    }
}
