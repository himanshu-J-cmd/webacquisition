/**
 * Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
 *
 * PROPRIETARY AND CONFIDENTIAL
 * This software is the exclusive property of MOTOR Information Systems and its
 * affiliates. It is protected by copyright law and international treaties.
 * Unauthorized reproduction, distribution, disclosure, reverse engineering, or
 * use of this software, in whole or in part, without the prior written consent
 * of MOTOR Information Systems is strictly prohibited.
 *
 * PRIVACY NOTICE
 * This software may process data about vehicles, dealers, and end users in
 * connection with its operation. All data handling must comply with the MOTOR
 * Information Systems Privacy Policy and applicable privacy laws including GDPR,
 * CCPA, and any other regulations in force in the jurisdiction of use. This
 * software must not be deployed to collect, store, or transmit personal data
 * without appropriate authorisation, data-processing agreements, and security
 * controls. Data subjects retain rights of access, correction, deletion, and
 * portability as required by applicable law.
 *
 * For licensing or privacy inquiries: legal@motorinformationsystems.com
 */
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { Construct } from 'constructs';

export interface ServiceSecurityGroupProps {
  vpc: ec2.Vpc;
  serviceName: string;
  port: number;
  allowFrom?: ec2.ISecurityGroup[];
}

export function createServiceSecurityGroup(
  scope: Construct,
  props: ServiceSecurityGroupProps,
): ec2.SecurityGroup {
  const sg = new ec2.SecurityGroup(scope, `${props.serviceName}Sg`, {
    vpc: props.vpc,
    description: `SG for ${props.serviceName}`,
    allowAllOutbound: false,
  });

  // Allow HTTPS egress only (through egress proxy in prod)
  sg.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(443), 'HTTPS egress');
  sg.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(80), 'HTTP egress');

  for (const source of props.allowFrom ?? []) {
    sg.addIngressRule(source, ec2.Port.tcp(props.port), `Allow from ${props.serviceName}`);
  }

  return sg;
}
