// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {IAccessControl} from "@openzeppelin/contracts/access/IAccessControl.sol";
import {Base64} from "@openzeppelin/contracts/utils/Base64.sol";
import {BaseTest} from "./Base.t.sol";
import {JourneyPass} from "../src/JourneyPass.sol";
import {TalentRegistry} from "../src/TalentRegistry.sol";

/// @notice Multi-talent categories on the Journey Pass, plus regression tests for review fixes.
contract JourneyPassCategoriesTest is BaseTest {
    JourneyPass internal jp;
    address internal passVerifier = makeAddr("passVerifier");
    uint256 internal demoId;

    event CategorySet(uint256 indexed athleteId, uint8 category);

    function setUp() public override {
        super.setUp();
        jp = new JourneyPass(admin, passVerifier, registry);
        vm.prank(admin);
        demoId = jp.createDemoAthlete("Jordan Reyes (fictional)", "soccer", "ipfs://demo-profile");
    }

    function _unauthorized(address who, bytes32 role) internal pure returns (bytes memory) {
        return abi.encodeWithSelector(IAccessControl.AccessControlUnauthorizedAccount.selector, who, role);
    }

    function _setCategory(uint256 athleteId, JourneyPass.TalentCategory c) internal {
        vm.prank(admin);
        jp.setCategory(athleteId, c);
    }

    // ---------------------------------------------------------------- categories

    function test_DefaultCategoryIsAthletics() public view {
        assertEq(uint256(jp.athleteCategory(demoId)), uint256(JourneyPass.TalentCategory.Athletics));
        assertEq(uint256(jp.athleteCategory(demoId)), 0);
    }

    function test_RealProfileDefaultsToAthletics() public {
        (uint256 talentId,) = _launchTalent(1 * USDC);
        vm.prank(admin);
        uint256 id = jp.createAthleteFromRegistry(talentId, "Verified Talent", "soccer", "ipfs://p");
        assertEq(uint256(jp.athleteCategory(id)), 0);
    }

    function test_AdminSetsCategory() public {
        _setCategory(demoId, JourneyPass.TalentCategory.Entrepreneurship);
        assertEq(uint256(jp.athleteCategory(demoId)), uint256(JourneyPass.TalentCategory.Entrepreneurship));
        assertEq(uint256(jp.athleteCategory(demoId)), 2);
    }

    function test_SetCategoryEmitsEvent() public {
        vm.expectEmit(true, false, false, true, address(jp));
        emit CategorySet(demoId, 3);
        _setCategory(demoId, JourneyPass.TalentCategory.CreativeTalent);
    }

    function test_NonAdminCannotSetCategory() public {
        bytes32 role = jp.DEFAULT_ADMIN_ROLE();

        vm.prank(passVerifier);
        vm.expectRevert(_unauthorized(passVerifier, role));
        jp.setCategory(demoId, JourneyPass.TalentCategory.LeadershipService);

        vm.prank(outsider);
        vm.expectRevert(_unauthorized(outsider, role));
        jp.setCategory(demoId, JourneyPass.TalentCategory.LeadershipService);

        assertEq(uint256(jp.athleteCategory(demoId)), 0);
    }

    function test_UnknownAthleteCategoryReverts() public {
        vm.expectRevert(abi.encodeWithSelector(JourneyPass.UnknownAthlete.selector, 42));
        jp.athleteCategory(42);

        vm.prank(admin);
        vm.expectRevert(abi.encodeWithSelector(JourneyPass.UnknownAthlete.selector, 42));
        jp.setCategory(42, JourneyPass.TalentCategory.CreativeTalent);
    }

    function test_EachCategoryRoundTrips() public {
        for (uint8 i; i < 5; ++i) {
            vm.expectEmit(true, false, false, true, address(jp));
            emit CategorySet(demoId, i);
            _setCategory(demoId, JourneyPass.TalentCategory(i));
            assertEq(uint256(jp.athleteCategory(demoId)), uint256(i));
        }
        assertEq(uint256(JourneyPass.TalentCategory.Athletics), 0);
        assertEq(uint256(JourneyPass.TalentCategory.AcademicsProfessions), 1);
        assertEq(uint256(JourneyPass.TalentCategory.Entrepreneurship), 2);
        assertEq(uint256(JourneyPass.TalentCategory.CreativeTalent), 3);
        assertEq(uint256(JourneyPass.TalentCategory.LeadershipService), 4);
    }

    function test_OutOfRangeCategoryRejected() public {
        vm.prank(admin);
        (bool ok,) = address(jp).call(abi.encodeWithSelector(JourneyPass.setCategory.selector, demoId, uint256(5)));
        assertFalse(ok, "category 5 must be rejected");
        assertEq(uint256(jp.athleteCategory(demoId)), 0);
    }

    function test_CategoryIsPerAthlete() public {
        vm.prank(admin);
        uint256 other = jp.createDemoAthlete("Sam Lee (fictional)", "chess", "ipfs://demo-2");
        _setCategory(other, JourneyPass.TalentCategory.AcademicsProfessions);
        assertEq(uint256(jp.athleteCategory(demoId)), 0);
        assertEq(uint256(jp.athleteCategory(other)), 1);
    }

    function test_SetCategoryLeavesAthleteDataUnchanged() public {
        vm.prank(fan1);
        jp.claim(demoId);
        JourneyPass.Athlete memory before = jp.athlete(demoId);
        _setCategory(demoId, JourneyPass.TalentCategory.LeadershipService);
        JourneyPass.Athlete memory afterSet = jp.athlete(demoId);

        assertEq(afterSet.exists, before.exists);
        assertEq(afterSet.open, before.open);
        assertEq(afterSet.demo, before.demo);
        assertEq(uint256(afterSet.passCount), uint256(before.passCount));
        assertEq(uint256(afterSet.verifiedCount), uint256(before.verifiedCount));
        assertEq(uint256(afterSet.createdAt), uint256(before.createdAt));
        assertEq(afterSet.registryTalentId, before.registryTalentId);
        assertEq(afterSet.name, before.name);
        assertEq(afterSet.sport, before.sport);
        assertEq(afterSet.profileURI, before.profileURI);
    }

    // ---------------------------------------------------------------- tokenURI

    function _expectedUri(string memory categoryName, uint256 claimedAt) internal pure returns (string memory) {
        string memory head = string.concat(
            '{"name":"Journey Pass: Jordan Reyes (fictional) #1",',
            '"description":"Free, non-transferable supporter pass. Recognition only; no financial rights.",'
        );
        string memory attrs = string.concat(
            '"attributes":[{"trait_type":"Athlete ID","value":1},',
            '{"trait_type":"Supporter number","value":1},',
            '{"trait_type":"Demo","value":"yes"},',
            '{"trait_type":"Category","value":"',
            categoryName,
            '"},'
        );
        string memory tail = string.concat(
            '{"trait_type":"Claimed at","display_type":"date","value":',
            vm.toString(claimedAt),
            '},{"trait_type":"Milestones witnessed","value":0}]}'
        );
        return string.concat("data:application/json;base64,", Base64.encode(bytes(string.concat(head, attrs, tail))));
    }

    function test_TokenURIShowsCategory() public {
        vm.prank(fan1);
        uint256 id = jp.claim(demoId);
        uint256 claimedAt = uint256(jp.pass(id).claimedAt);

        assertEq(jp.tokenURI(id), _expectedUri("Athletics", claimedAt));

        _setCategory(demoId, JourneyPass.TalentCategory.AcademicsProfessions);
        assertEq(jp.tokenURI(id), _expectedUri("Academics & Professions", claimedAt));

        _setCategory(demoId, JourneyPass.TalentCategory.Entrepreneurship);
        assertEq(jp.tokenURI(id), _expectedUri("Entrepreneurship", claimedAt));

        _setCategory(demoId, JourneyPass.TalentCategory.CreativeTalent);
        assertEq(jp.tokenURI(id), _expectedUri("Creative Talent", claimedAt));

        _setCategory(demoId, JourneyPass.TalentCategory.LeadershipService);
        assertEq(jp.tokenURI(id), _expectedUri("Leadership & Service", claimedAt));
    }

    // ---------------------------------------------------------------- review regressions

    /// @dev Separation of duties: the admin wallet must not also start as the verifier.
    function test_Regression_ConstructorRejectsSameAdminAndVerifier() public {
        vm.expectRevert(JourneyPass.SameAdminAndVerifier.selector);
        new JourneyPass(admin, admin, registry);

        vm.expectRevert(JourneyPass.SameAdminAndVerifier.selector);
        new JourneyPass(admin, admin, TalentRegistry(address(0)));
    }

    function test_Regression_ConstructorRejectsZeroAddresses() public {
        vm.expectRevert(JourneyPass.ZeroAddress.selector);
        new JourneyPass(address(0), passVerifier, registry);
        vm.expectRevert(JourneyPass.ZeroAddress.selector);
        new JourneyPass(admin, address(0), registry);
    }

    function test_Regression_AdminIsNotVerifierAtDeploy() public view {
        assertFalse(jp.hasRole(jp.VERIFIER_ROLE(), admin));
        assertFalse(jp.hasRole(jp.DEFAULT_ADMIN_ROLE(), passVerifier));
    }

    function test_Regression_NameWithQuoteOrControlCharRejected() public {
        vm.startPrank(admin);
        vm.expectRevert(JourneyPass.BadText.selector);
        jp.createDemoAthlete('Bad "name"', "soccer", "ipfs://x");
        vm.expectRevert(JourneyPass.BadText.selector);
        jp.createDemoAthlete("Back\\slash", "soccer", "ipfs://x");
        vm.expectRevert(JourneyPass.BadText.selector);
        jp.createDemoAthlete("New\nline", "soccer", "ipfs://x");
        vm.expectRevert(JourneyPass.BadText.selector);
        jp.createDemoAthlete("", "soccer", "ipfs://x");
        vm.expectRevert(JourneyPass.BadText.selector);
        jp.createDemoAthlete(
            "123456789012345678901234567890123456789012345678901234567890123456789012345678901", "soccer", "ipfs://x"
        );
        // exactly 80 bytes is fine
        jp.createDemoAthlete(
            "12345678901234567890123456789012345678901234567890123456789012345678901234567890", "soccer", "ipfs://x"
        );
        vm.stopPrank();
    }

    function test_Regression_OperatorCannotMovePass() public {
        vm.prank(fan1);
        uint256 id = jp.claim(demoId);
        vm.prank(fan1);
        jp.setApprovalForAll(fan2, true);

        vm.prank(fan2);
        vm.expectRevert(JourneyPass.Soulbound.selector);
        jp.safeTransferFrom(fan1, fan2, id, "");
        assertEq(jp.ownerOf(id), fan1);
    }

    function test_Regression_VerifiedMilestoneCannotBeReverifiedOrRejected() public {
        vm.prank(admin);
        uint256 idx = jp.proposeMilestone(demoId, "Regional squad", "ipfs://p", bytes32(0));
        vm.prank(passVerifier);
        jp.verifyMilestone(demoId, idx, "Confirmed");

        vm.startPrank(passVerifier);
        vm.expectRevert(abi.encodeWithSelector(JourneyPass.NotProposed.selector, idx));
        jp.verifyMilestone(demoId, idx, "again");
        vm.expectRevert(abi.encodeWithSelector(JourneyPass.NotProposed.selector, idx));
        jp.rejectMilestone(demoId, idx, "flip");
        vm.expectRevert(abi.encodeWithSelector(JourneyPass.UnknownMilestone.selector, idx + 1));
        jp.verifyMilestone(demoId, idx + 1, "out of range");
        vm.stopPrank();

        assertEq(uint256(jp.athlete(demoId).verifiedCount), 1);
    }

    // ---------------------------------------------------------------- fuzz: pass counts

    function _supporter(uint256 i) internal pure returns (address) {
        return address(uint160(0x100000 + i));
    }

    /// @dev passCount always equals the number of passes minted for that athlete.
    function testFuzz_PassCountMatchesMintedPasses(uint8 rawA, uint8 rawB) public {
        uint256 nA = bound(uint256(rawA), 0, 30);
        uint256 nB = bound(uint256(rawB), 0, 30);
        vm.prank(admin);
        uint256 otherId = jp.createDemoAthlete("Sam Lee (fictional)", "chess", "ipfs://demo-2");

        uint256 maxN = nA > nB ? nA : nB;
        for (uint256 i; i < maxN; ++i) {
            address s = _supporter(i);
            if (i < nA) {
                vm.prank(s);
                uint256 t = jp.claim(demoId);
                assertEq(uint256(jp.pass(t).serial), i + 1);
                assertEq(uint256(jp.pass(t).athleteId), demoId);
            }
            if (i < nB) {
                vm.prank(s);
                uint256 t2 = jp.claim(otherId);
                assertEq(uint256(jp.pass(t2).serial), i + 1);
                assertEq(uint256(jp.pass(t2).athleteId), otherId);
            }
        }

        assertEq(uint256(jp.athlete(demoId).passCount), nA);
        assertEq(uint256(jp.athlete(otherId).passCount), nB);
        assertEq(jp.totalPasses(), nA + nB);

        uint256 countA;
        uint256 countB;
        for (uint256 tokenId = 1; tokenId <= jp.totalPasses(); ++tokenId) {
            uint256 aid = jp.pass(tokenId).athleteId;
            if (aid == demoId) ++countA;
            else if (aid == otherId) ++countB;
        }
        assertEq(countA, nA);
        assertEq(countB, nB);
    }
}
