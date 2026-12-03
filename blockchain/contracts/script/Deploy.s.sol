// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {ReportIntegrityAnchor} from "../src/ReportIntegrityAnchor.sol";

contract Deploy is Script {
    uint256 constant ARBITRUM_ONE_CHAIN_ID = 42161;
    uint256 constant ARBITRUM_SEPOLIA_CHAIN_ID = 421614;
    uint256 constant LOCAL_ANVIL_CHAIN_ID = 31337;

    function run() external {
        bool local = vm.envOr("LOCAL_DEPLOYMENT", false);
        require(
            block.chainid == ARBITRUM_ONE_CHAIN_ID
                || block.chainid == ARBITRUM_SEPOLIA_CHAIN_ID
                || (local && block.chainid == LOCAL_ANVIL_CHAIN_ID),
            "unsupported chain"
        );

        address admin = vm.envAddress("ADMIN_ADDRESS");
        address anchorer = vm.envAddress("ANCHOR_ADDRESS");
        require(admin != address(0) && anchorer != address(0), "zero role address");
        require(admin != anchorer, "admin and relayer must be distinct");

        vm.startBroadcast();
        ReportIntegrityAnchor c = new ReportIntegrityAnchor(admin, anchorer);
        vm.stopBroadcast();

        console.log("chainId", block.chainid);
        console.log("ReportIntegrityAnchor", address(c));
    }
}
