// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {IAccessControl} from "@openzeppelin/contracts/access/IAccessControl.sol";
import {ReportIntegrityAnchor} from "../src/ReportIntegrityAnchor.sol";
import {IReportIntegrityAnchor} from "../src/IReportIntegrityAnchor.sol";

contract ReportIntegrityAnchorTest is Test {
    ReportIntegrityAnchor c;
    address admin = address(0xA11CE);
    address relayer = address(0xB0B);
    address stranger = address(0xBAD);

    bytes32 constant BATCH = keccak256("batch-1");
    bytes32 constant ROOT = keccak256("root-1");
    bytes32 constant SCHEMA = keccak256("1.0");

    event RootAnchored(
        bytes32 indexed batchId, bytes32 indexed merkleRoot, uint64 leafCount, bytes32 schemaHash, address indexed submitter
    );
    event RoleGranted(bytes32 indexed role, address indexed account, address indexed sender);
    event RoleRevoked(bytes32 indexed role, address indexed account, address indexed sender);

    function setUp() public {
        c = new ReportIntegrityAnchor(admin, relayer);
    }

    function test_constructorAssignsRolesAndEmitsEvents() public {
        bytes32 defaultAdminRole = c.DEFAULT_ADMIN_ROLE();
        bytes32 anchorRole = c.ANCHOR_ROLE();

        vm.expectEmit(true, true, true, true);
        emit RoleGranted(defaultAdminRole, admin, address(this));
        vm.expectEmit(true, true, true, true);
        emit RoleGranted(anchorRole, relayer, address(this));
        ReportIntegrityAnchor deployed = new ReportIntegrityAnchor(admin, relayer);

        assertTrue(deployed.hasRole(defaultAdminRole, admin));
        assertTrue(deployed.hasRole(anchorRole, relayer));
        assertFalse(deployed.hasRole(anchorRole, admin));
        assertFalse(deployed.hasRole(defaultAdminRole, relayer));
        assertEq(deployed.getRoleAdmin(anchorRole), defaultAdminRole);
    }

    function test_authorisedAnchorStoresRoot() public {
        assertFalse(c.isAnchored(BATCH));
        vm.prank(relayer);
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
        (bytes32 r, uint64 n, bytes32 s, address who) = c.getRoot(BATCH);
        assertEq(r, ROOT);
        assertEq(n, 5);
        assertEq(s, SCHEMA);
        assertEq(who, relayer);
        assertTrue(c.isAnchored(BATCH));
    }

    function test_interfaceExposesIsAnchoredAndAnchorOperations() public {
        IReportIntegrityAnchor iface = IReportIntegrityAnchor(address(c));
        assertFalse(iface.isAnchored(BATCH));

        vm.prank(relayer);
        iface.anchorRoot(BATCH, ROOT, 5, SCHEMA);

        assertTrue(iface.isAnchored(BATCH));
        (bytes32 r, uint64 n, bytes32 s, address who) = iface.getRoot(BATCH);
        assertEq(r, ROOT);
        assertEq(n, 5);
        assertEq(s, SCHEMA);
        assertEq(who, relayer);
    }

    function test_emitsEvent() public {
        vm.expectEmit(true, true, true, true);
        emit RootAnchored(BATCH, ROOT, 5, SCHEMA, relayer);
        vm.prank(relayer);
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
    }

    function test_unauthorisedReverts() public {
        bytes32 role = c.ANCHOR_ROLE();
        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, role));
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
        assertFalse(c.isAnchored(BATCH));
    }

    function test_adminCannotAnchorWithoutRole() public {
        bytes32 role = c.ANCHOR_ROLE();
        vm.prank(admin);
        vm.expectRevert(abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, admin, role));
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
        assertFalse(c.isAnchored(BATCH));
    }

    function test_duplicateBatchReverts() public {
        vm.startPrank(relayer);
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
        vm.expectRevert(abi.encodeWithSelector(ReportIntegrityAnchor.BatchAlreadyAnchored.selector, BATCH));
        c.anchorRoot(BATCH, keccak256("other"), 6, SCHEMA);
        vm.stopPrank();
        (bytes32 r, uint64 n, bytes32 s, address who) = c.getRoot(BATCH);
        assertEq(r, ROOT); // original is untouched
        assertEq(n, 5);
        assertEq(s, SCHEMA);
        assertEq(who, relayer);
        assertTrue(c.isAnchored(BATCH));
    }

    function test_zeroValuesRevert() public {
        vm.startPrank(relayer);
        vm.expectRevert(ReportIntegrityAnchor.ZeroBatchId.selector);
        c.anchorRoot(bytes32(0), ROOT, 5, SCHEMA);
        vm.expectRevert(ReportIntegrityAnchor.ZeroRoot.selector);
        c.anchorRoot(BATCH, bytes32(0), 5, SCHEMA);
        vm.expectRevert(ReportIntegrityAnchor.ZeroLeafCount.selector);
        c.anchorRoot(BATCH, ROOT, 0, SCHEMA);
        vm.expectRevert(ReportIntegrityAnchor.ZeroSchemaHash.selector);
        c.anchorRoot(BATCH, ROOT, 5, bytes32(0));
        vm.stopPrank();
    }

    function test_unknownBatchReverts() public {
        vm.expectRevert(abi.encodeWithSelector(ReportIntegrityAnchor.BatchNotFound.selector, BATCH));
        c.getRoot(BATCH);
        assertFalse(c.isAnchored(BATCH));

        vm.prank(relayer);
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
        assertTrue(c.isAnchored(BATCH));
        assertFalse(c.isAnchored(keccak256("other-batch")));
    }

    function test_maxLeafCount() public {
        vm.prank(relayer);
        c.anchorRoot(BATCH, ROOT, type(uint64).max, SCHEMA);
        (, uint64 n,,) = c.getRoot(BATCH);
        assertEq(n, type(uint64).max);
    }

    function test_roleRevocationAndRotation() public {
        bytes32 role = c.ANCHOR_ROLE();
        address newRelayer = address(0xC0DE);

        vm.startPrank(admin);
        vm.expectEmit(true, true, true, true);
        emit RoleRevoked(role, relayer, admin);
        c.revokeRole(role, relayer);

        vm.expectEmit(true, true, true, true);
        emit RoleGranted(role, newRelayer, admin);
        c.grantRole(role, newRelayer);
        vm.stopPrank();

        assertFalse(c.hasRole(role, relayer));
        assertTrue(c.hasRole(role, newRelayer));

        vm.prank(relayer);
        vm.expectRevert(abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, relayer, role));
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);

        vm.prank(newRelayer);
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
        (,,, address who) = c.getRoot(BATCH);
        assertEq(who, newRelayer);
        assertTrue(c.isAnchored(BATCH));
    }

    function test_relayerCanRenounceRole() public {
        bytes32 role = c.ANCHOR_ROLE();

        vm.prank(relayer);
        vm.expectEmit(true, true, true, true);
        emit RoleRevoked(role, relayer, relayer);
        c.renounceRole(role, relayer);

        assertFalse(c.hasRole(role, relayer));

        vm.prank(relayer);
        vm.expectRevert(abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, relayer, role));
        c.anchorRoot(BATCH, ROOT, 5, SCHEMA);
    }

    function test_onlyAdminManagesRoles() public {
        bytes32 defaultAdminRole = c.DEFAULT_ADMIN_ROLE();
        bytes32 role = c.ANCHOR_ROLE();

        vm.prank(stranger);
        vm.expectRevert(
            abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, defaultAdminRole)
        );
        c.grantRole(role, stranger);

        vm.prank(relayer);
        vm.expectRevert(
            abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, relayer, defaultAdminRole)
        );
        c.grantRole(role, stranger);

        vm.prank(stranger);
        vm.expectRevert(
            abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, defaultAdminRole)
        );
        c.revokeRole(role, relayer);
    }

    function test_constructorRejectsZeroAddress() public {
        vm.expectRevert(ReportIntegrityAnchor.ZeroAddress.selector);
        new ReportIntegrityAnchor(address(0), relayer);
        vm.expectRevert(ReportIntegrityAnchor.ZeroAddress.selector);
        new ReportIntegrityAnchor(admin, address(0));
        vm.expectRevert(ReportIntegrityAnchor.ZeroAddress.selector);
        new ReportIntegrityAnchor(address(0), address(0));
    }

    function testFuzz_distinctBatchesIndependent(bytes32 b1, bytes32 b2, bytes32 r1, bytes32 r2) public {
        vm.assume(b1 != b2 && b1 != bytes32(0) && b2 != bytes32(0));
        vm.assume(r1 != bytes32(0) && r2 != bytes32(0));
        vm.startPrank(relayer);
        c.anchorRoot(b1, r1, 1, SCHEMA);
        c.anchorRoot(b2, r2, 2, SCHEMA);
        vm.stopPrank();
        assertTrue(c.isAnchored(b1));
        assertTrue(c.isAnchored(b2));
        (bytes32 g1,,,) = c.getRoot(b1);
        (bytes32 g2,,,) = c.getRoot(b2);
        assertEq(g1, r1);
        assertEq(g2, r2);
    }
}
